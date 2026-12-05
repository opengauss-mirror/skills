#!/usr/bin/env python3
"""Deploy and operate private openGauss lab instances on one Linux host."""
import argparse
import contextlib
import errno
import fcntl
import getpass
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import uuid

os.umask(0o077)


def fail(message):
    raise ValueError(message)


def quote_setting(value):
    return "'" + str(value).replace("'", "''").replace("\\", "\\\\") + "'"


SPAN = 12
PREFERRED = (15432, 15452)
AUTO_TRIES = 128


class PortBusy(ValueError):
    pass


def port_arg(value):
    if value == "auto":
        return None
    if not value.isascii() or not value.isdigit() or not 1024 <= int(value) <= 65536 - SPAN:
        raise argparse.ArgumentTypeError("use auto or a SQL port from 1024 to 65524")
    return int(value)


def available(base):
    for port in range(base, base + SPAN):
        for kind in (socket.SOCK_STREAM, socket.SOCK_DGRAM):
            with socket.socket(socket.AF_INET, kind) as s:
                try:
                    s.bind(("127.0.0.1", port))
                except OSError as exc:
                    if exc.errno != errno.EADDRINUSE:
                        raise
                    proto = "TCP" if kind == socket.SOCK_STREAM else "UDP"
                    raise PortBusy(f"{proto} 127.0.0.1:{port} is in use (SQL base {base}).") from exc


def claim(base, leases):
    # Linux abstract Unix sockets coordinate simultaneous init/start operations
    # by this user, including partially overlapping windows. Release on exit.
    with contextlib.ExitStack() as attempt:
        for port in range(base, base + SPAN):
            lock = attempt.enter_context(socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM))
            try:
                lock.bind(f"\0opengauss-build-deploy.{os.getuid()}.{port}")
            except OSError as exc:
                if exc.errno != errno.EADDRINUSE:
                    raise
                raise PortBusy(f"Another lab operation is selecting port {port} (SQL base {base}).") from exc
        available(base)
        leases.enter_context(attempt.pop_all())


def select_ports(requested, leases):
    selected = list(requested)
    fixed = [p for p in requested if p is not None]
    if len(fixed) == 2 and abs(fixed[0] - fixed[1]) < SPAN:
        fail("Primary and standby port ranges overlap; separate their bases by at least 12 or use auto.")
    for port in fixed:
        claim(port, leases)
    for i, port in enumerate(requested):
        if port is not None:
            continue
        for offset in range(AUTO_TRIES):
            base = PREFERRED[i] + 20 * offset
            if any(p is not None and abs(base - p) < SPAN for p in selected):
                continue
            try:
                claim(base, leases)
            except PortBusy:
                continue
            selected[i] = base
            break
        else:
            fail(f"No free block of {SPAN} ports in the {AUTO_TRIES} automatic candidates; specify a free base.")
    return selected


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(2**20), b""):
            h.update(block)
    return h.hexdigest()


class Lab:
    def __init__(self, root, cfg):
        self.root, self.cfg = root, cfg
        self.home = Path(cfg["install"])
        self.nodes = {"single": cfg["port"]} if cfg["mode"] == "single" else {
            "primary": cfg["port"], "standby": cfg["standby_port"]}
        self.sock = root / "socket"
        self.env = dict(os.environ, GAUSSHOME=str(self.home), GAUSSLOG=str(root/"logs"),
                        LD_LIBRARY_PATH=str(self.home/"lib") + (":" + os.environ["LD_LIBRARY_PATH"] if os.environ.get("LD_LIBRARY_PATH") else ""),
                        PATH=str(self.home/"bin")+":"+os.environ.get("PATH","/usr/bin:/bin"),
                        PGCLIENTENCODING="UTF8", LC_ALL="C")
        for key in ("PGHOST", "PGPORT", "PGUSER", "PGDATABASE", "PGPASSWORD", "PGPASSFILE", "OG_DB_PASSWORD", "PGDATA", "PGOPTIONS"):
            self.env.pop(key, None)

    def run(self, prog, args, timeout=150, log=None):
        result = subprocess.run([str(self.home/"bin"/prog), *map(str, args)], env=self.env,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, errors="replace", timeout=timeout)
        # gs_ctl diagnostics on some branches print the replication UUID.
        out = re.sub(r"(?i)(repl_uuid(?:\s+is|\s*=)?\s*)[A-Za-z0-9]{16,}",r"\1<redacted>",result.stdout)
        if log:
            with (self.root/"logs"/log).open("a") as f: f.write(out)
        if result.returncode:
            raise RuntimeError(f"{prog} exited {result.returncode}: {out[-1800:]}")
        return out.strip()

    def alive(self, node):
        dat = self.root/node
        pidfile = dat/"postmaster.pid"
        if not pidfile.exists(): return False
        entries = pidfile.read_text().splitlines()
        if len(entries) < 2 or not entries[0].isdigit() or Path(entries[1]).resolve() != dat:
            fail(f"Unrecognized PID file under {dat}; inspect it before proceeding.")
        proc = Path("/proc")/entries[0]
        if not proc.exists(): fail(f"Stale PID file under {dat}; inspect before restart.")
        if proc.stat().st_uid != os.getuid() or not (proc/"exe").samefile(self.home/"bin/gaussdb"):
            fail(f"PID {entries[0]} does not identify this installation.")
        cmd = (proc/"cmdline").read_bytes().split(b"\0")
        if not any(a == b"-D" and i+1<len(cmd) and cmd[i+1]==os.fsencode(dat) for i,a in enumerate(cmd)):
            fail(f"PID {entries[0]} uses an unexpected data directory.")
        return True

    def sql(self, node, statement):
        if not self.alive(node): fail(f"{node} is stopped.")
        return self.run("gsql", ["-X", "-A", "-t", "-v", "ON_ERROR_STOP=1", "-h", self.sock,
                                 "-p", self.nodes[node], "-d", "postgres", "-c", statement], timeout=25)

    def values(self, node, statement):
        return [v for v in self.sql(node, statement).splitlines() if v.strip() and not v.startswith("total time:")]

    def ctl(self, node, *args):
        return self.run("gs_ctl", [args[0], "-D", self.root/node, *args[1:]], timeout=640,
                        log=node+"-ctl.log")

    def start_node(self, node):
        if self.alive(node): return
        available(self.nodes[node])
        opts = ["-Z", "single_node"] if node=="single" else ["-M", node]
        self.ctl(node, "start", *opts, "-w", "-t", "120", "-l", self.root/"logs"/(node+".log"))
        if not self.alive(node): fail(f"{node} did not start.")

    def stop_node(self, node):
        if self.alive(node): self.ctl(node, "stop", "-m", "fast", "-w", "-t", "120")

    def start(self):
        newly_started=[]
        try:
            for n in self.nodes:
                if not self.alive(n):
                    newly_started.append(n)
                    self.start_node(n)
            return self.status()
        except BaseException:
            for n in reversed(newly_started):
                with contextlib.suppress(Exception): self.stop_node(n)
            raise

    def config(self,node,token):
        p = self.nodes[node]
        result = f"""
port = {p}
listen_addresses = '127.0.0.1'
unix_socket_directory = {quote_setting(self.sock)}
shared_buffers = 128MB
max_process_memory = 3GB
max_connections = 40
comm_control_port = {p+10}
comm_sctp_port = {p+11}
"""
        if node!="single":
            other = self.nodes["standby" if node=="primary" else "primary"]
            result+=f"""
wal_level = hot_standby
hot_standby = on
max_wal_senders = 4
wal_keep_segments = 64
replication_type = 1
local_bind_address = '127.0.0.1'
application_name = 'oglab_{node}'
synchronous_standby_names = ''
repl_auth_mode = 'uuid'
repl_uuid = '{token}'
replconninfo1 = 'localhost=127.0.0.1 localport={p+6} localheartbeatport={p+7} localservice={p+8} remotehost=127.0.0.1 remoteport={other+6} remoteheartbeatport={other+7} remoteservice={other+8}'
"""
        return result

    def initialize(self, password):
        for p in self.nodes.values(): available(p)
        for folder in [self.sock, self.root/"logs"]: folder.mkdir(mode=0o700)
        first=next(iter(self.nodes))
        if len(os.fsencode(self.sock))+len("/.s.PGSQL.65535.lock")>=107:
            fail("Unix socket path too long; choose a shorter lab root.")
        with tempfile.NamedTemporaryFile(mode="w", dir=self.root, prefix=".init-",encoding="utf-8") as tmp:
            tmp.write(password+"\n"); tmp.flush()
            self.run("gs_initdb", ["-D",self.root/first,"--nodename=oglab","--dbcompatibility=A",
                                  "--locale=C","-E","UTF8","--auth-local=trust","--auth-host=sha256",
                                  "--pwfile="+tmp.name],log="init.log")
        default=(self.root/first/"postgresql.conf").read_text()
        hba="local all all trust\n"
        # Unix socket parent is 0700; TCP is restricted to loopback.
        token=secrets.token_hex(20)
        user=pwd.getpwuid(os.getuid()).pw_name
        if len(self.nodes)==2:
            if not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_-]*",user): fail("Choose a standard Linux database username.")
            # Normal gs_ctl build and walreceiver supply the shared repl_uuid as
            # a startup option. Only internal replication on loopback uses this rule.
            hba+=f'host replication "{user}" 127.0.0.1/32 trust\n'
        hba+="host replication all 127.0.0.1/32 reject\nhost all all 127.0.0.1/32 sha256\n"
        for n in self.nodes:
            dat=self.root/n
            if n=="standby": dat.mkdir(mode=0o700)
            (dat/"postgresql.conf").write_text(default+self.config(n,token))
            (dat/"pg_hba.conf").write_text(hba)
        self.start_node(first)
        if "standby" in self.nodes:
            # The destination was created above and has never contained an instance.
            self.ctl("standby","build","-b","full","-q")
            self.start_node("standby")

    def status(self):
        result={}
        for n,p in self.nodes.items():
            live=self.alive(n)
            entry={"data":str(self.root/n),"port":p,"running":live}
            if live:
                row=self.values(n,"SELECT pg_is_in_recovery(), current_setting('data_directory'), current_setting('port');")[0].split("|")
                if Path(row[1]).resolve()!=self.root/n or int(row[2])!=p: fail("Connected to a different instance.")
                entry.update(recovery=row[0],version=self.values(n,"SELECT version();")[0])
                if len(self.nodes)==2:
                    query=self.ctl(n,"query")
                    for field in ("local_role","db_state"):
                        match=re.search(r"^\s*"+field+r"\s*:\s*(\w+)",query,re.M)
                        if match: entry[field]=match.group(1)
            result[n]=entry
        return result

    def verify(self):
        info=self.status()
        for n in self.nodes:
            if not info[n]["running"] or info[n]["recovery"]!=("t" if n=="standby" else "f"):
                fail(f"Unexpected role or stopped node: {n}")
        first=next(iter(self.nodes))
        key=uuid.uuid4().hex
        table="public.oglab_probe_"+key
        self.sql(first,f"CREATE TABLE {table} (val text PRIMARY KEY);")
        try:
            self.sql(first,f"INSERT INTO {table} VALUES ('{key}');")
            if self.values(first,f"SELECT val FROM {table};")!=[key]: fail("Primary read-back failed.")
            if 'standby' in self.nodes:
                until=time.monotonic()+60
                while time.monotonic()<until:
                    count=self.values("standby",f"SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' AND c.relname='oglab_probe_{key}';")
                    if count==['1'] and self.values("standby",f"SELECT val FROM {table};")==[key]: break
                    time.sleep(0.5)
                else: fail("Standby did not replay the committed row within 60 seconds.")
                stream=self.values("primary","SELECT state, sync_state FROM pg_stat_replication;")
                if not any(line.split("|")[0].lower()=="streaming" for line in stream):
                    fail("No streaming sender: "+repr(stream))
                try:
                    self.sql("standby",f"BEGIN; INSERT INTO {table} VALUES ('negative_control'); ROLLBACK;")
                except RuntimeError as exc:
                    if not re.search(r"ERROR:.*(?:read.only|during recovery)",str(exc),re.I):
                        raise
                else: fail("Standby accepted an INSERT in the rolled-back control transaction.")
                info["replication"]={"sender":stream,"committed_value":key,"standby_value":key,"standby_write_rejected":True}
            else: info["write_read"]={"committed_value":key,"read_value":key}
        finally: self.sql(first,f"DROP TABLE {table};")
        return info


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    subs=parser.add_subparsers(dest="action",required=True)
    init=subs.add_parser("init",help="create and start a fresh lab")
    init.add_argument("--mode",choices=["single","primary-standby"],required=True)
    init.add_argument("--install",type=Path,required=True,help="installed GAUSSHOME")
    init.add_argument("--port",type=port_arg,metavar="PORT|auto",help="single/primary SQL port (default: auto, prefers 15432)")
    init.add_argument("--standby-port",type=port_arg,metavar="PORT|auto",help="standby SQL port (default: auto, prefers 15452)")
    for p in [init]+[subs.add_parser(n) for n in ("status","verify","start","stop")]:
        p.add_argument("--root",type=Path,required=True,help="private lab directory; must be new for init")
    with contextlib.ExitStack() as leases:
        operate(parser.parse_args(), leases)


def operate(a, leases):
    if os.geteuid()==0: fail("Run as a non-root database OS user.")
    root=a.root.expanduser().resolve()
    if a.action=="init":
        app=a.install.expanduser().resolve(strict=True)
        for name in ("gaussdb","gs_ctl","gs_initdb","gsql"):
            if not os.access(app/"bin"/name,os.X_OK): fail(f"Missing executable: {name}")
        if root.exists(): fail(f"Lab root already exists: {root}")
        pwd_input=os.environ.get("OG_DB_PASSWORD") or getpass.getpass("Initial database password: ")
        if not pwd_input or any(c in pwd_input for c in "\n\r\0"): fail("Supply a single-line database password.")
        bases=select_ports([a.port] if a.mode=="single" else [a.port,a.standby_port], leases)
        a.port=bases[0]
        if a.mode=="primary-standby": a.standby_port=bases[1]
        root.mkdir(mode=0o700,parents=True,exist_ok=False)
    st=root.stat()
    if st.st_uid!=os.getuid() or st.st_mode&0o077: fail("Lab root must belong to this OS user with permissions 0700.")
    if a.action!="init" and not (root/"lab.json").is_file(): fail("No lab.json in this directory.")
    with (root/".control.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        config=root/"lab.json"
        if a.action=="init":
            cfg=dict(format=1,mode=a.mode,install=str(app),root=str(root),port=a.port,standby_port=a.standby_port,ready=False)
            config.write_text(json.dumps(cfg,indent=2))
        else:
            cfg=json.loads(config.read_text())
            if cfg.get("format")!=1 or cfg.get("root")!=str(root) or cfg.get("mode") not in ("single","primary-standby"):
                fail("Not a recognized lab at its original location.")
        lab=Lab(root,cfg)
        if a.action=="init":
            try:
                lab.initialize(pwd_input)
                info=lab.verify()
            except BaseException:
                for n in reversed(list(lab.nodes)):
                    with contextlib.suppress(Exception): lab.stop_node(n)
                raise
            cfg.update(ready=True,gaussdb_sha256=sha(app/"bin/gaussdb"))
            pending=root/"lab.json.new"
            pending.write_text(json.dumps(cfg,indent=2))
            pending.replace(config)
        elif a.action=="stop":
            for n in reversed(list(lab.nodes)): lab.stop_node(n)
            info=lab.status()
        elif a.action=="status": info=lab.status()
        else:
            if not cfg.get("ready") or cfg.get("gaussdb_sha256")!=sha(lab.home/"bin/gaussdb"):
                fail("Lab incomplete or database binary changed; inspect the installation.")
            if a.action=="start":
                for node, base in lab.nodes.items():
                    if not lab.alive(node): claim(base, leases)
                info=lab.start()
            else: info=lab.verify()
        print(json.dumps(info,indent=2,ensure_ascii=False))

if __name__=="__main__":
    try: main()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        sys.exit(str(exc))
