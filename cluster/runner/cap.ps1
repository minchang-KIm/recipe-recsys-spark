# 지정한 제목의 창을 찾아 그 창 영역을 PNG로 저장한다.
# 사용: powershell -ExecutionPolicy Bypass -File cap.ps1 -Name 01_env -Title FP-RUNNER [-Delay 1]
param([Parameter(Mandatory=$true)][string]$Name, [string]$Title = "FP-RUNNER", [int]$Delay = 1)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
Add-Type @"
using System; using System.Text; using System.Runtime.InteropServices;
public class W {
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
  public delegate bool EnumProc(IntPtr h, IntPtr l);
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc f, IntPtr l);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int c);
  [DllImport("user32.dll")] public static extern bool BringWindowToTop(IntPtr h);
  [DllImport("user32.dll")] public static extern void keybd_event(byte k, byte s, int f, int e);
  [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr h);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr hdc, uint f);
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int L, T, R, B; }
  [DllImport("dwmapi.dll")] public static extern int DwmGetWindowAttribute(IntPtr h, int a, out RECT r, int s);
  public static IntPtr Find(string t) {
    IntPtr found = IntPtr.Zero;
    EnumWindows(delegate(IntPtr h, IntPtr l) {
      if (!IsWindowVisible(h)) return true;
      var sb = new StringBuilder(512); GetWindowText(h, sb, 512);
      if (sb.ToString().IndexOf(t, StringComparison.OrdinalIgnoreCase) >= 0) { found = h; return false; }
      return true; }, IntPtr.Zero);
    return found;
  }
}
"@
[W]::SetProcessDPIAware() | Out-Null
$h = [W]::Find($Title)
if ($h -eq [IntPtr]::Zero) { Write-Error "window not found: $Title" }
if ([W]::IsIconic($h)) { [W]::ShowWindow($h, 9) | Out-Null }
[W]::keybd_event(0x12, 0, 0, 0); [W]::keybd_event(0x12, 0, 2, 0)
[W]::BringWindowToTop($h) | Out-Null; [W]::SetForegroundWindow($h) | Out-Null
Start-Sleep -Seconds $Delay
$r = New-Object W+RECT
[W]::DwmGetWindowAttribute($h, 9, [ref]$r, [System.Runtime.InteropServices.Marshal]::SizeOf($r)) | Out-Null
$w = $r.R - $r.L; $hgt = $r.B - $r.T
# 다른 창에 가려져 있어도 해당 창 내용만 렌더링한다 (PrintWindow, PW_RENDERFULLCONTENT)
$wr = New-Object W+RECT; [W]::GetWindowRect($h, [ref]$wr) | Out-Null
$full = New-Object System.Drawing.Bitmap ($wr.R - $wr.L), ($wr.B - $wr.T)
$g0 = [System.Drawing.Graphics]::FromImage($full); $hdc = $g0.GetHdc()
[W]::PrintWindow($h, $hdc, 2) | Out-Null; $g0.ReleaseHdc($hdc); $g0.Dispose()
$bmp = New-Object System.Drawing.Bitmap $w, $hgt
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.DrawImage($full, (New-Object System.Drawing.Rectangle 0,0,$w,$hgt), (New-Object System.Drawing.Rectangle ($r.L-$wr.L),($r.T-$wr.T),$w,$hgt), [System.Drawing.GraphicsUnit]::Pixel)
$full.Dispose()
$dir = Join-Path (Split-Path -Parent $PSScriptRoot) 'evidence'
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$out = Join-Path $dir ($Name + '.png')
$bmp.Save($out, [System.Drawing.Imaging.ImageFormat]::Png)
$g.Dispose(); $bmp.Dispose()
Write-Output "saved $out ($w x $hgt)"
