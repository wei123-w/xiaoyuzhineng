using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.Json;

namespace XiaoYuGIS.AddIn;

internal sealed record StandaloneAiSettings(string BaseUrl, string Model, string ApiKey)
{
    private static string ConfigPath => Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "XiaoYuGIS", "arcgis-pro-ai.json");

    internal static StandaloneAiSettings Load()
    {
        try
        {
            using var json = JsonDocument.Parse(File.ReadAllText(ConfigPath));
            var root = json.RootElement;
            var encrypted = Convert.FromBase64String(root.GetProperty("key").GetString() ?? "");
            return new(root.GetProperty("base_url").GetString() ?? "", root.GetProperty("model").GetString() ?? "", Unprotect(encrypted));
        }
        catch { return new("https://api.openai.com/v1", "", ""); }
    }

    internal static void Save(string baseUrl, string model, string apiKey)
    {
        var directory = Path.GetDirectoryName(ConfigPath)!;
        Directory.CreateDirectory(directory);
        var encrypted = Convert.ToBase64String(Protect(Encoding.UTF8.GetBytes(apiKey)));
        var temp = ConfigPath + ".tmp";
        File.WriteAllText(temp, JsonSerializer.Serialize(new { base_url = baseUrl.TrimEnd('/'), model, key = encrypted }), Encoding.UTF8);
        File.Move(temp, ConfigPath, true);
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct DataBlob { public int Size; public IntPtr Data; }

    [DllImport("crypt32.dll", CharSet = CharSet.Unicode, SetLastError = true, EntryPoint = "CryptProtectData")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool CryptProtectData(ref DataBlob input, string description, IntPtr entropy, IntPtr reserved, IntPtr prompt, int flags, out DataBlob output);

    [DllImport("crypt32.dll", CharSet = CharSet.Unicode, SetLastError = true, EntryPoint = "CryptUnprotectData")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool CryptUnprotectData(ref DataBlob input, IntPtr description, IntPtr entropy, IntPtr reserved, IntPtr prompt, int flags, out DataBlob output);

    [DllImport("kernel32.dll", EntryPoint = "LocalFree")]
    private static extern IntPtr LocalFree(IntPtr memory);

    private static byte[] Protect(byte[] bytes) => Transform(bytes, true);
    private static string Unprotect(byte[] bytes) => Encoding.UTF8.GetString(Transform(bytes, false));

    private static byte[] Transform(byte[] bytes, bool protect)
    {
        var inputPtr = Marshal.AllocHGlobal(bytes.Length);
        Marshal.Copy(bytes, 0, inputPtr, bytes.Length);
        var input = new DataBlob { Size = bytes.Length, Data = inputPtr };
        DataBlob output = default;
        try
        {
            var ok = protect
                ? CryptProtectData(ref input, "XiaoYu GIS AI", IntPtr.Zero, IntPtr.Zero, IntPtr.Zero, 1, out output)
                : CryptUnprotectData(ref input, IntPtr.Zero, IntPtr.Zero, IntPtr.Zero, IntPtr.Zero, 1, out output);
            if (!ok) throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
            var result = new byte[output.Size];
            Marshal.Copy(output.Data, result, 0, output.Size);
            return result;
        }
        finally
        {
            Marshal.FreeHGlobal(inputPtr);
            if (output.Data != IntPtr.Zero) LocalFree(output.Data);
        }
    }
}
