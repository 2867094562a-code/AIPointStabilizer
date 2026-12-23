# Embedded in Uninstall.exe. Only remove that exact temporary copy after it exits.
& {
    $ErrorActionPreference = 'Stop'
    $name = $env:AI_POINT_HELPER_NAME
    if ($name -cnotmatch '^AI-Point-[a-f0-9]{32}\.exe$') { return }
    $file = Join-Path ([IO.Path]::GetTempPath()) $name
    $helper = Get-Process -Id ([int]$env:AI_POINT_HELPER_PID) -ErrorAction SilentlyContinue
    if ($null -ne $helper) {
        if ($helper.Path -ne $file) { return }
        $helper.WaitForExit()
    }
    for ($attempt = 0; $attempt -lt 30; $attempt++) {
        try {
            $item = Get-Item -LiteralPath $file
            if ($item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) { return }
            $sha = [Security.Cryptography.SHA256]::Create()
            try {
                $stream = [IO.File]::OpenRead($file)
                try { $hash = [BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-', '') }
                finally { $stream.Dispose() }
            } finally { $sha.Dispose() }
            if ($hash -ne $env:AI_POINT_HELPER_HASH) { return }
            Remove-Item -LiteralPath $file
            return
        } catch [System.IO.IOException] {
            Start-Sleep -Milliseconds 150
        } catch [System.UnauthorizedAccessException] {
            Start-Sleep -Milliseconds 150
        }
    }
}
