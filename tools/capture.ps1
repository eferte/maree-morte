# capture.ps1 - capture une fenetre par nom de processus, sans la passer au premier plan.
# -Do "k:1|c:650,480|d:900,700,1300|r:900,700,1300|w:500" : touche, clic, glisser, clic droit glisse, pause (coordonnees client) ; z:3 agrandit, z:9 restaure ; p:x,y deplace un instant le vrai curseur.
param([string]$Name, [string]$Out, [string]$Do = "", [int]$Wait = 400)
Add-Type -AssemblyName System.Drawing
Add-Type @"
using System; using System.Runtime.InteropServices;
public class W {
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int L, T, R, B; }
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr dc, uint f);
  [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int c);
  [StructLayout(LayoutKind.Sequential)] public struct PT { public int X, Y; }
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
  [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr h, IntPtr after, int x, int y, int cx, int cy, uint f);
  [DllImport("user32.dll")] public static extern bool GetCursorPos(out PT p);
}
"@
[W]::SetProcessDPIAware() | Out-Null
$p = Get-Process -Name $Name -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne 0 } | Select-Object -First 1
if (-not $p) { "no window for $Name"; exit 1 }
$hw = $p.MainWindowHandle
function Get-LParam([int]$x, [int]$y) { [IntPtr](($y -shl 16) -bor ($x -band 0xFFFF)) }
if ($Do -ne "") {
  foreach ($a in $Do.Split("|")) {
    $k = $a.Substring(0, 1); $v = $a.Substring(2)
    if ($k -eq "z") {
      [W]::ShowWindow($hw, [int]$v) | Out-Null
      Start-Sleep -Milliseconds 800
    } elseif ($k -eq "p") {
      $xy = $v.Split(","); $r = New-Object W+RECT; [W]::GetWindowRect($hw, [ref]$r) | Out-Null
      [W]::SetWindowPos($hw, [IntPtr](-1), 0, 0, 0, 0, 0x13) | Out-Null
      $old = New-Object W+PT; [W]::GetCursorPos([ref]$old) | Out-Null
      [W]::SetCursorPos($r.L + [int]$xy[0], $r.T + [int]$xy[1]) | Out-Null
      Start-Sleep -Milliseconds 150
      [W]::SetCursorPos($r.L + [int]$xy[0] + 6, $r.T + [int]$xy[1] + 4) | Out-Null
      Start-Sleep -Milliseconds 250
      [W]::SetCursorPos($old.X, $old.Y) | Out-Null
      [W]::SetWindowPos($hw, [IntPtr](-2), 0, 0, 0, 0, 0x13) | Out-Null
    } elseif ($k -eq "k") {
      $ch = [int][char]$v
      $vk = [int][char]($v.ToUpper())
      [W]::PostMessage($hw, 0x100, [IntPtr]$vk, [IntPtr]1) | Out-Null
      [W]::PostMessage($hw, 0x102, [IntPtr]$ch, [IntPtr]1) | Out-Null
      [W]::PostMessage($hw, 0x101, [IntPtr]$vk, [IntPtr]0xC0000001) | Out-Null
      Start-Sleep -Milliseconds 200
    } elseif ($k -eq "c" -or $k -eq "m") {
      $xy = $v.Split(","); $l = Get-LParam ([int]$xy[0]) ([int]$xy[1])
      [W]::PostMessage($hw, 0x200, [IntPtr]0, $l) | Out-Null
      Start-Sleep -Milliseconds 120
      if ($k -eq "c") {
        [W]::PostMessage($hw, 0x201, [IntPtr]1, $l) | Out-Null
        Start-Sleep -Milliseconds 60
        [W]::PostMessage($hw, 0x202, [IntPtr]0, $l) | Out-Null
      }
      Start-Sleep -Milliseconds 250
    } elseif ($k -eq "d") {
      $xy = $v.Split(","); $y = [int]$xy[1]; $x0 = [int]$xy[0]; $x1 = [int]$xy[2]
      [W]::PostMessage($hw, 0x200, [IntPtr]0, (Get-LParam $x0 $y)) | Out-Null
      [W]::PostMessage($hw, 0x201, [IntPtr]1, (Get-LParam $x0 $y)) | Out-Null
      for ($i = 1; $i -le 10; $i++) {
        Start-Sleep -Milliseconds 40
        [W]::PostMessage($hw, 0x200, [IntPtr]1, (Get-LParam ([int]($x0 + ($x1 - $x0) * $i / 10)) $y)) | Out-Null
      }
      Start-Sleep -Milliseconds 80
      [W]::PostMessage($hw, 0x202, [IntPtr]0, (Get-LParam $x1 $y)) | Out-Null
      Start-Sleep -Milliseconds 250
    } elseif ($k -eq "r") {
      $xy = $v.Split(","); $y = [int]$xy[1]
      [W]::PostMessage($hw, 0x204, [IntPtr]2, (Get-LParam ([int]$xy[0]) $y)) | Out-Null
      Start-Sleep -Milliseconds 120
      [W]::PostMessage($hw, 0x200, [IntPtr]2, (Get-LParam ([int]$xy[2]) $y)) | Out-Null
      Start-Sleep -Milliseconds 120
      [W]::PostMessage($hw, 0x205, [IntPtr]0, (Get-LParam ([int]$xy[2]) $y)) | Out-Null
      Start-Sleep -Milliseconds 250
    } elseif ($k -eq "w") { Start-Sleep -Milliseconds ([int]$v) }
  }
}
Start-Sleep -Milliseconds $Wait
$r = New-Object W+RECT
[W]::GetWindowRect($hw, [ref]$r) | Out-Null
$w = $r.R - $r.L; $h = $r.B - $r.T
$bmp = New-Object System.Drawing.Bitmap $w, $h
$g = [System.Drawing.Graphics]::FromImage($bmp)
$dc = $g.GetHdc()
[W]::PrintWindow($hw, $dc, 2) | Out-Null
$g.ReleaseHdc($dc)
$bmp.Save($Out, [System.Drawing.Imaging.ImageFormat]::Png)
"saved $Out ${w}x${h}"
