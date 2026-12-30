$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
$assets = Join-Path (Split-Path -Parent $PSScriptRoot) 'assets'

function Rounded-Rectangle([float]$x, [float]$y, [float]$width, [float]$height, [float]$radius) {
    $path = [System.Drawing.Drawing2D.GraphicsPath]::new()
    $diameter = $radius * 2
    $path.AddArc($x, $y, $diameter, $diameter, 180, 90)
    $path.AddArc(($x + $width - $diameter), $y, $diameter, $diameter, 270, 90)
    $path.AddArc(($x + $width - $diameter), ($y + $height - $diameter), $diameter, $diameter, 0, 90)
    $path.AddArc($x, ($y + $height - $diameter), $diameter, $diameter, 90, 90)
    $path.CloseFigure()
    return $path
}

$bitmap = [System.Drawing.Bitmap]::new(256, 256)
$graphics = [System.Drawing.Graphics]::FromImage($bitmap)
$graphics.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
$graphics.Clear([System.Drawing.Color]::Transparent)
$background = Rounded-Rectangle 0 0 256 256 58
$gradient = [System.Drawing.Drawing2D.LinearGradientBrush]::new(
    [System.Drawing.Rectangle]::new(0, 0, 256, 256),
    [System.Drawing.ColorTranslator]::FromHtml('#193D70'),
    [System.Drawing.ColorTranslator]::FromHtml('#0B1631'),
    45)
$graphics.FillPath($gradient, $background)

$signal = [System.Drawing.Pen]::new([System.Drawing.ColorTranslator]::FromHtml('#56E3CD'), 9)
$signal.StartCap = $signal.EndCap = [System.Drawing.Drawing2D.LineCap]::Round
$graphics.DrawArc($signal, 44, 44, 168, 168, 205, 235)
$graphics.DrawArc($signal, 60, 60, 136, 136, 207, 220)

$white = [System.Drawing.SolidBrush]::new([System.Drawing.Color]::White)
$handle = [System.Drawing.Pen]::new([System.Drawing.Color]::White, 9)
$handlePath = Rounded-Rectangle 97 84 62 37 10
$graphics.DrawPath($handle, $handlePath)
$case = Rounded-Rectangle 66 105 124 79 13
$graphics.FillPath($white, $case)
$stripe = [System.Drawing.SolidBrush]::new([System.Drawing.ColorTranslator]::FromHtml('#BDD4E8'))
$graphics.FillRectangle($stripe, 66, 131, 124, 7)
$clasp = [System.Drawing.SolidBrush]::new([System.Drawing.ColorTranslator]::FromHtml('#168D91'))
$claspPath = Rounded-Rectangle 119 126 18 18 4
$graphics.FillPath($clasp, $claspPath)
$graphics.Dispose()
$bitmap.Save((Join-Path $assets 'app-icon.png'), [System.Drawing.Imaging.ImageFormat]::Png)

$frames = foreach ($size in @(16, 24, 32, 48, 64, 128, 256)) {
    $small = [System.Drawing.Bitmap]::new($size, $size)
    $draw = [System.Drawing.Graphics]::FromImage($small)
    $draw.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
    $draw.PixelOffsetMode = [System.Drawing.Drawing2D.PixelOffsetMode]::HighQuality
    $draw.DrawImage($bitmap, 0, 0, $size, $size)
    $draw.Dispose()
    $stream = [System.IO.MemoryStream]::new()
    $small.Save($stream, [System.Drawing.Imaging.ImageFormat]::Png)
    $small.Dispose()
    $bytes = $stream.ToArray()
    $stream.Dispose()
    [pscustomobject]@{ Size = $size; Bytes = $bytes }
}
$bitmap.Dispose()
$writer = [System.IO.BinaryWriter]::new([System.IO.File]::Create((Join-Path $assets 'app-icon.ico')))
try {
    $writer.Write([uint16]0)
    $writer.Write([uint16]1)
    $writer.Write([uint16]$frames.Count)
    $offset = 6 + 16 * $frames.Count
    foreach ($frame in $frames) {
        $dimension = if ($frame.Size -eq 256) { 0 } else { $frame.Size }
        $writer.Write([byte]$dimension)
        $writer.Write([byte]$dimension)
        $writer.Write([byte]0)
        $writer.Write([byte]0)
        $writer.Write([uint16]1)
        $writer.Write([uint16]32)
        $writer.Write([uint32]$frame.Bytes.Length)
        $writer.Write([uint32]$offset)
        $offset += $frame.Bytes.Length
    }
    foreach ($frame in $frames) {
        $writer.Write([byte[]]$frame.Bytes)
    }
} finally {
    $writer.Dispose()
}
