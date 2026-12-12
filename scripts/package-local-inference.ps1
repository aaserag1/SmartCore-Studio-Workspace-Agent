param(
    [string] $Archive = '',
    [string] $Destination = ''
)

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
$buildRoot = Join-Path $repoRoot 'build'
if (!$Destination) { $Destination = Join-Path $buildRoot 'local-inference' }
if (Test-Path -LiteralPath $Destination) { throw 'Choose a new runtime directory.' }

$release = 'b13043'
$asset = "llama-$release-bin-win-cpu-x64.zip"
$sha = 'cda6bd83045242f4d1490bc7ff7bf44720db61e71175d23a67c7a86cc5d57886'
$releaseUrl = "https://github.com/ggml-org/llama.cpp/releases/download/$release/$asset"
New-Item -Path $buildRoot -ItemType Directory -Force | Out-Null
if (!$Archive) {
    $Archive = Join-Path $buildRoot $asset
    if (!(Test-Path -LiteralPath $Archive)) {
        Invoke-WebRequest -Uri $releaseUrl -OutFile $Archive -TimeoutSec 180
    }
}
if ((Get-FileHash -LiteralPath $Archive -Algorithm SHA256).Hash -ne $sha) {
    throw 'llama.cpp archive failed SHA-256 verification.'
}

New-Item -Path $Destination -ItemType Directory | Out-Null
$zip = [IO.Compression.ZipFile]::OpenRead((Resolve-Path -LiteralPath $Archive).Path)
try {
    foreach ($entry in $zip.Entries) {
        if ($entry.Name -match '^(llama-server\.exe|llama-server-impl\.dll|llama-common\.dll|llama\.dll|mtmd\.dll|ggml(?:-[a-z0-9-]+)?\.dll|libomp\.dll|LICENSE(?:-[A-Za-z0-9-]+)?)$') {
            [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, (Join-Path $Destination $entry.Name))
        }
    }
} finally {
    $zip.Dispose()
}
if (!(Test-Path -LiteralPath (Join-Path $Destination 'llama-server.exe'))) {
    throw 'The archive did not contain llama-server.exe.'
}
Invoke-WebRequest -Uri "https://raw.githubusercontent.com/ggml-org/llama.cpp/$release/LICENSE" -OutFile (Join-Path $Destination 'LICENSE-llama.cpp') -TimeoutSec 30
Write-Output "Bundle ready: $Destination"
