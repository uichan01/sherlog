# Re-export existing SHERLOG artwork for Windows; never modify the source assets.
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
$projectRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
$brandRoot = Join-Path $projectRoot 'assets\brand'
$outputRoot = Join-Path $projectRoot 'frontend\build'
New-Item -ItemType Directory -Force -Path $outputRoot | Out-Null

function New-Canvas([int]$Width, [int]$Height) {
    $bitmap = [Drawing.Bitmap]::new($Width, $Height, [Drawing.Imaging.PixelFormat]::Format24bppRgb)
    return $bitmap
}
function New-Graphics($Bitmap) {
    $graphics = [Drawing.Graphics]::FromImage($Bitmap)
    $graphics.Clear([Drawing.Color]::White)
    $graphics.InterpolationMode = [Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
    $graphics.PixelOffsetMode = [Drawing.Drawing2D.PixelOffsetMode]::HighQuality
    return $graphics
}

$wordmark = [Drawing.Image]::FromFile((Join-Path $brandRoot 'sherlog-logo.png'))
try {
    $header = New-Canvas 150 57
    $graphics = New-Graphics $header
    try {
        $graphics.DrawImage($wordmark, [Drawing.Rectangle]::new(9, 6, 132, 44))
        $header.Save((Join-Path $outputRoot 'installer-header.bmp'), [Drawing.Imaging.ImageFormat]::Bmp)
    } finally { $graphics.Dispose(); $header.Dispose() }

    $sidebar = New-Canvas 164 314
    $graphics = New-Graphics $sidebar
    try {
        $graphics.DrawImage($wordmark, [Drawing.Rectangle]::new(10, 106, 144, 48))
        $sidebar.Save((Join-Path $outputRoot 'installer-sidebar.bmp'), [Drawing.Imaging.ImageFormat]::Bmp)
    } finally { $graphics.Dispose(); $sidebar.Dispose() }
} finally { $wordmark.Dispose() }

# Preserve every original favicon frame, including its original transparency.
# Add the larger frames required by Windows packaging from the best source frame.
$source = [IO.File]::ReadAllBytes((Join-Path $brandRoot 'favicon.ico'))
$count = [BitConverter]::ToUInt16($source, 4)
$frames = [Collections.Generic.List[object]]::new()
for ($index = 0; $index -lt $count; $index++) {
    $position = 6 + 16 * $index
    $size = [BitConverter]::ToUInt32($source, $position + 8)
    $offset = [BitConverter]::ToUInt32($source, $position + 12)
    $frames.Add(@{ Header = $source[$position..($position + 7)]; Data = $source[$offset..($offset + $size - 1)] })
}
$icon = [Drawing.Icon]::new((Join-Path $brandRoot 'favicon.ico'), 48, 48)
$best = $icon.ToBitmap()
try {
    foreach ($size in @(64, 128, 256)) {
        $bitmap = [Drawing.Bitmap]::new($size, $size, [Drawing.Imaging.PixelFormat]::Format32bppArgb)
        $graphics = [Drawing.Graphics]::FromImage($bitmap)
        $stream = [IO.MemoryStream]::new()
        try {
            $graphics.Clear([Drawing.Color]::Transparent)
            $graphics.InterpolationMode = [Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
            $graphics.PixelOffsetMode = [Drawing.Drawing2D.PixelOffsetMode]::HighQuality
            $graphics.DrawImage($best, [Drawing.Rectangle]::new(0, 0, $size, $size))
            $bitmap.Save($stream, [Drawing.Imaging.ImageFormat]::Png)
            $dimension = if ($size -eq 256) { 0 } else { $size }
            $frames.Add(@{ Header = [byte[]]@($dimension, $dimension, 0, 0, 1, 0, 32, 0); Data = $stream.ToArray() })
        } finally { $stream.Dispose(); $graphics.Dispose(); $bitmap.Dispose() }
    }
} finally { $best.Dispose(); $icon.Dispose() }
$file = [IO.File]::Create((Join-Path $outputRoot 'icon.ico'))
$writer = [IO.BinaryWriter]::new($file)
try {
    $writer.Write([uint16]0); $writer.Write([uint16]1); $writer.Write([uint16]$frames.Count)
    $offset = 6 + 16 * $frames.Count
    foreach ($frame in $frames) {
        $writer.Write([byte[]]$frame.Header)
        $writer.Write([uint32]$frame.Data.Length); $writer.Write([uint32]$offset)
        $offset += $frame.Data.Length
    }
    foreach ($frame in $frames) { $writer.Write([byte[]]$frame.Data) }
} finally { $writer.Dispose(); $file.Dispose() }
Write-Output 'Generated SHERLOG Windows icon and NSIS bitmaps from assets/brand.'
