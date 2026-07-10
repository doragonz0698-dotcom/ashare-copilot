using System;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Windows.Forms;

namespace AShareCopilotLauncher
{
    internal static class Program
    {
        [STAThread]
        private static int Main(string[] args)
        {
            string projectRoot = FindProjectRoot();
            if (String.IsNullOrEmpty(projectRoot))
            {
                MessageBox.Show(
                    "Cannot find open_dashboard.ps1. Put this launcher in the AShare Copilot project folder or its dist folder.",
                    "AShare Copilot",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Error);
                return 1;
            }

            string scriptPath = Path.Combine(projectRoot, "open_dashboard.ps1");
            string arguments = "-NoProfile -ExecutionPolicy Bypass -File " + Quote(scriptPath) + " -Browser msedge.exe -ForceRestart -LiveHoldings";

            try
            {
                ProcessStartInfo startInfo = new ProcessStartInfo();
                startInfo.FileName = "powershell.exe";
                startInfo.Arguments = arguments;
                startInfo.WorkingDirectory = projectRoot;
                startInfo.UseShellExecute = false;
                startInfo.CreateNoWindow = true;
                startInfo.WindowStyle = ProcessWindowStyle.Hidden;
                startInfo.RedirectStandardOutput = true;
                startInfo.RedirectStandardError = true;
                startInfo.StandardOutputEncoding = Encoding.UTF8;
                startInfo.StandardErrorEncoding = Encoding.UTF8;

                using (Process process = Process.Start(startInfo))
                {
                    string output = process.StandardOutput.ReadToEnd();
                    string error = process.StandardError.ReadToEnd();
                    process.WaitForExit();
                    if (process.ExitCode != 0)
                    {
                        MessageBox.Show(
                            TrimForDialog(output + Environment.NewLine + error),
                            "AShare Copilot failed to start",
                            MessageBoxButtons.OK,
                            MessageBoxIcon.Error);
                        return process.ExitCode;
                    }
                }
            }
            catch (Exception ex)
            {
                MessageBox.Show(ex.Message, "AShare Copilot failed to start", MessageBoxButtons.OK, MessageBoxIcon.Error);
                return 1;
            }

            return 0;
        }

        private static string FindProjectRoot()
        {
            string current = AppDomain.CurrentDomain.BaseDirectory;
            for (int i = 0; i < 5 && !String.IsNullOrEmpty(current); i++)
            {
                if (File.Exists(Path.Combine(current, "open_dashboard.ps1")))
                {
                    return current;
                }
                DirectoryInfo parent = Directory.GetParent(current.TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar));
                current = parent == null ? null : parent.FullName;
            }
            return null;
        }

        private static string Quote(string value)
        {
            return "\"" + value.Replace("\"", "\\\"") + "\"";
        }

        private static string TrimForDialog(string text)
        {
            if (String.IsNullOrWhiteSpace(text))
            {
                return "No diagnostic output was returned.";
            }
            text = text.Trim();
            if (text.Length <= 3000)
            {
                return text;
            }
            return text.Substring(text.Length - 3000);
        }
    }
}
