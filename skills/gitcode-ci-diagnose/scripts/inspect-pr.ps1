<#
.SYNOPSIS
Collect read-only evidence for a GitCode PR. Requires PowerShell 7.
.PARAMETER PrUrl
Public GitCode PR URL.
.PARAMETER HtmlPath
Use a saved HTML page without network requests.
.PARAMETER LogPath
Optional local task log. No commands from the log are executed.
.PARAMETER OutDir
Directory for collected evidence.
#>
[CmdletBinding()]
param(
 [Parameter(Mandatory)][string]$PrUrl,
 [string]$HtmlPath,
 [string]$LogPath,
 [Parameter(Mandatory)][string]$OutDir
)
$ErrorActionPreference = 'Stop'
$uri = [uri]$PrUrl
if ($uri.Scheme -ne 'https' -or $uri.Host -ne 'gitcode.com' -or $uri.AbsolutePath -notmatch '^/([^/]+)/([^/]+)/pull/(\d+)/?$') {
 throw 'Expected https://gitcode.com/<owner>/<repo>/pull/<number>'
}
$prNumber = [int]$Matches[3]
New-Item -ItemType Directory -Path $OutDir -Force | Out-Null
$limitations = [Collections.Generic.List[string]]::new()
if ($HtmlPath) { $html = Get-Content -LiteralPath $HtmlPath -Raw }
else { $html = (Invoke-WebRequest -Uri $PrUrl -TimeoutSec 30).Content }
$html | Set-Content -LiteralPath (Join-Path $OutDir 'pr.html') -Encoding utf8
$title = [Net.WebUtility]::HtmlDecode([regex]::Match($html,'<title>(.*?)</title>','Singleline').Groups[1].Value)
$text = [Net.WebUtility]::HtmlDecode(($html -replace '(?is)<script\b[^>]*>.*?</script>',' ' -replace '(?is)<style\b[^>]*>.*?</style>',' ' -replace '<[^>]+>',"`n"))
$text | Set-Content -LiteralPath (Join-Path $OutDir 'page.txt') -Encoding utf8
$labels = @(); $sha = $null; $project = $null; $notes = @(); $discussionComplete = $false
$match = [regex]::Match($html,'<script[^>]*id="__NUXT_DATA__"[^>]*>([\s\S]*?)</script>')
if ($match.Success) {
 try {
  $data = ConvertFrom-Json -InputObject $match.Groups[1].Value -Depth 100
  # Nuxt payload values are array references; only resolve required fields.
  $pr = $data | Where-Object { $_ -is [pscustomobject] -and $_.PSObject.Properties.Name -contains 'target_project_id' -and $_.PSObject.Properties.Name -contains 'iid' } | Select-Object -First 1
  if ($pr -and $data[$pr.iid] -eq $prNumber) {
   $sha = $data[$pr.sha]; $project = $data[$pr.target_project_id]
   # GitCode separates repository and enterprise labels on the PR itself.
   # Discussion labelList is a selection catalog, NOT current PR state.
   $labelRefs = @($data[$pr.labels]) + @($data[$pr.enterprise_labels])
   $labels = @($labelRefs | ForEach-Object { $label=$data[$_]; if ($label -is [string]) {$label} elseif ($null -ne $label.name) {$data[$label.name]} })
  } else { $limitations.Add('PR metadata not found in Nuxt payload.') }
 } catch { $limitations.Add('Nuxt payload could not be parsed; use page evidence only.') }
} else { $limitations.Add('No Nuxt payload; page may be a login or error response.') }
if ($HtmlPath) { $limitations.Add('Offline snapshot: no live discussions requested.') }
elseif ($project) {
 for ($page=1; $page -le 10; $page++) {
  $api = "https://web-api.gitcode.com/issuepr/api/v1/projects/$project/merge_requests/$prNumber/discussions?page=$page&per_page=100"
  try {
   $response = Invoke-WebRequest -Uri $api -TimeoutSec 30
   $json = ConvertFrom-Json -InputObject $response.Content -Depth 100
   $response.Content | Set-Content -LiteralPath (Join-Path $OutDir "discussions-$page.json") -Encoding utf8
   $batch = if ($json -is [array]) {@($json)} elseif ($json.PSObject.Properties.Name -contains 'data' -and $json.data -is [array]) {@($json.data)} else {$null}
   if ($null -eq $batch) { $limitations.Add('Unrecognized discussion response schema.'); break }
   foreach ($discussion in $batch) {
    foreach ($note in @($discussion.notes)) {
     if ($null -ne $note) { $notes += [pscustomobject]@{id=$note.id;createdAt=$note.created_at;author=$note.author.username;body=$note.body} }
    }
   }
   if ($batch.Count -lt 100) {$discussionComplete=$true; break}
   if ($page -eq 10) {$limitations.Add('Discussion page limit reached; results incomplete.')}
  } catch {
   $status = if ($_.Exception.Response) {[int]$_.Exception.Response.StatusCode} else {'network-or-parse-error'}
   $limitations.Add("Discussion request stopped: $status. No failure root cause can be inferred from this access failure.")
   break
  }
 }
}
$sources = @([pscustomobject]@{name='page.txt';text=$text})
foreach ($note in $notes) {$sources += [pscustomobject]@{name="note-$($note.id)";text=$note.body}}
if ($LogPath) {
 $log = Get-Content -LiteralPath $LogPath -Raw
 $log | Set-Content -LiteralPath (Join-Path $OutDir 'job.log') -Encoding utf8
 $sources += [pscustomobject]@{name='job.log';text=$log}
}
$candidates = @(); $links = @()
# Robot tables often put the only build/report URL in an href, not visible text.
# Extract these even if the discussion API is unavailable. Never auto-fetch them.
foreach ($anchor in [regex]::Matches($html,'(?is)<a\b[^>]*href="([^"]+)"')) {
 $href=[Net.WebUtility]::HtmlDecode($anchor.Groups[1].Value)
 if ($href -match '^https?://') {$links += $href}
}
foreach ($source in $sources) {
 $lines = $source.text -split '\r?\n'
 for ($i=0; $i -lt $lines.Count; $i++) {
  if ($lines[$i] -match '(?i)fatal error:|error:|FAILED|失败|segmentation fault|assertion|timed out|no space left|undefined reference') {
   if ($candidates.Count -lt 100) {$candidates += [pscustomobject]@{source=$source.name;line=$i+1;text=$lines[$i]}}
  }
 }
 $links += @([regex]::Matches($source.text,'https?://[^\s<>"\)]+') | ForEach-Object Value)
}
$summary = [ordered]@{
 prUrl=$PrUrl;collectedAt=(Get-Date).ToUniversalTime().ToString('o');offline=[bool]$HtmlPath
 title=$title;headSha=$sha;projectId=$project;currentLabels=@($labels)
 discussionsComplete=$discussionComplete;notes=@($notes);links=@($links|Select-Object -Unique)
 errorCandidates=@($candidates);limitations=@($limitations)
 conclusion='Evidence collection only. Error candidates and failure labels do not establish a root cause.'
}
$summary | ConvertTo-Json -Depth 20 | Set-Content -LiteralPath (Join-Path $OutDir 'evidence.json') -Encoding utf8
[pscustomobject]@{Title=$title;HeadSha=$sha;Labels=($labels -join ', ');Notes=$notes.Count;DiscussionsComplete=$discussionComplete;Limitations=@($limitations);Evidence=(Join-Path $OutDir 'evidence.json')} | ConvertTo-Json -Depth 5
