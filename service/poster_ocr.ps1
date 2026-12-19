# Local Windows OCR only. The image path is data, never a command.
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.SoftwareBitmap, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrResult, Windows.Foundation, ContentType=WindowsRuntime]
$operation = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation' + [char]96 + '1'
} | Select-Object -First 1
function Wait-PosterOperation($request, $type) {
    $task = $operation.MakeGenericMethod($type).Invoke($null, @($request))
    return $task.GetAwaiter().GetResult()
}
$language = [Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages | Where-Object { $_.LanguageTag -like 'ko*' } | Select-Object -First 1
if (-not $language) { exit 3 }
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($language)
function Read-PosterBitmap($bitmap) {
    try {
        $result = Wait-PosterOperation ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
        foreach ($line in $result.Lines) { [Console]::WriteLine($line.Text) }
    } finally { $bitmap.Dispose() }
}
$stream = [System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream(
    [System.IO.File]::OpenRead($env:NEXTMOVE_POSTER_PATH))
try {
    $decoder = Wait-PosterOperation ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    if (([long]$decoder.PixelWidth * $decoder.PixelHeight) -gt 18000000 -or
        [Math]::Max($decoder.PixelWidth, $decoder.PixelHeight) -gt [Windows.Media.Ocr.OcrEngine]::MaxImageDimension) { exit 4 }
    Read-PosterBitmap (Wait-PosterOperation ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap]))
    # A second pass targets small print on compact flyers and large display type on full posters.
    try {
        $scale = if ($decoder.PixelWidth -lt 900) { 2.0 } else { 0.5 }
        $width = [int]($decoder.PixelWidth * $scale)
        $height = [int]($decoder.PixelHeight * $scale)
        if ($width -gt 0 -and $height -gt 0 -and ([long]$width * $height) -le 18000000 -and
            [Math]::Max($width, $height) -le [Windows.Media.Ocr.OcrEngine]::MaxImageDimension) {
            $transform = [Windows.Graphics.Imaging.BitmapTransform, Windows.Graphics.Imaging, ContentType=WindowsRuntime]::new()
            $transform.ScaledWidth = $width
            $transform.ScaledHeight = $height
            $op = $decoder.GetSoftwareBitmapAsync([Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8,
                [Windows.Graphics.Imaging.BitmapAlphaMode]::Ignore, $transform,
                [Windows.Graphics.Imaging.ExifOrientationMode]::IgnoreExifOrientation,
                [Windows.Graphics.Imaging.ColorManagementMode]::DoNotColorManage)
            $scaled = Wait-PosterOperation $op ([Windows.Graphics.Imaging.SoftwareBitmap])
            [Console]::WriteLine([char]30)
            Read-PosterBitmap $scaled
        }
    } catch { [Console]::Error.WriteLine('Optional OCR pass unavailable') }
} finally { $stream.Dispose() }
