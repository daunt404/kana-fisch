// kana macro, made by kana (daunt404): https://github.com/daunt404/kana-fisch
// Copyright 2026 kana (daunt404). GNU GPL version 3 with the credit terms in NOTICE, no warranty. See LICENSE.
// If you share this or a changed version, keep this notice, credit kana and share your code under the same license.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

static class KanaUpdate
{
    const string App = "kana macro.exe";
    const string Helper = "kana-update.exe";

    static bool Inside(string root, string candidate)
    {
        return candidate.StartsWith(root + Path.DirectorySeparatorChar,
                                    StringComparison.OrdinalIgnoreCase);
    }

    static string FileUnder(string root, string relative)
    {
        string full = Path.GetFullPath(Path.Combine(root, relative));
        if (!Inside(root, full)) throw new IOException("An update path is outside the app folder.");
        for (string item = full; Inside(root, item); item = Path.GetDirectoryName(item))
            if ((File.Exists(item) || Directory.Exists(item)) &&
                (File.GetAttributes(item) & FileAttributes.ReparsePoint) != 0)
                throw new IOException("The updater cannot follow a linked file or folder.");
        return full;
    }

    sealed class Swap
    {
        public string Target;
        public string Backup;
        public bool Inspected;
        public bool Installed;
    }

    [STAThread]
    static int Main(string[] args)
    {
        if (args.Length != 3) return 2;
        var changes = new List<Swap>();
        try
        {
            string root = Path.GetFullPath(args[0]);
            string stage = Path.GetFullPath(args[1]);
            if (!Inside(root, stage) || !String.Equals(Path.GetDirectoryName(stage), root,
                    StringComparison.OrdinalIgnoreCase) ||
                !Path.GetFileName(stage).StartsWith(".kana-update-", StringComparison.Ordinal) ||
                (File.GetAttributes(stage) & FileAttributes.ReparsePoint) != 0)
                throw new IOException("Invalid update staging folder.");
            int pid = Int32.Parse(args[2]);
            Process app = null;
            try { app = Process.GetProcessById(pid); }
            catch (ArgumentException) { }
            using (app)
            {
                if (app != null && !app.WaitForExit(20000))
                    throw new IOException("Close kana macro before installing the update.");
            }
            string data = Path.Combine(stage, "files");
            string backup = Path.Combine(stage, "backup");
            foreach (string item in File.ReadAllLines(Path.Combine(stage,"files.txt")))
            {
                if (item != App && item != Helper && !item.StartsWith("_internal/", StringComparison.Ordinal))
                    throw new IOException("The update tried to replace a personal file.");
                string name = Path.GetFileName(item);
                if (name.Equals("rods.json", StringComparison.OrdinalIgnoreCase) ||
                    name.Equals("update-source.txt", StringComparison.OrdinalIgnoreCase))
                    throw new IOException("The update tried to replace a settings file.");
                var swap = new Swap { Target = FileUnder(root,item), Backup = FileUnder(backup,item) };
                string source = FileUnder(data,item);
                changes.Add(swap);
                Directory.CreateDirectory(Path.GetDirectoryName(swap.Target));
                if (File.Exists(swap.Target))
                {
                    Directory.CreateDirectory(Path.GetDirectoryName(swap.Backup));
                    File.Move(swap.Target,swap.Backup);
                    swap.Inspected = true;
                }
                File.Move(source,swap.Target);
                swap.Installed = true;
            }
            Process.Start(new ProcessStartInfo(Path.Combine(root,App)) {
                WorkingDirectory = root, UseShellExecute = false
            });
            // The verified stage is a direct child of the installation.
            try { Directory.Delete(stage,true); }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
            return 0;
        }
        catch (Exception error)
        {
            bool restored = true;
            for (int n = changes.Count-1; n >= 0; n--)
            {
                var swap = changes[n];
                try
                {
                    if (swap.Installed) File.Delete(swap.Target);
                    if (swap.Inspected) File.Move(swap.Backup,swap.Target);
                }
                catch (IOException) { restored = false; }
                catch (UnauthorizedAccessException) { restored = false; }
            }
            MessageBox.Show(error.Message + (restored
                ? "\n\nYour original files are still in place. You can reopen kana macro."
                : "\n\nSome files could not be restored. The backups are in the update staging folder."),
                "kana macro update", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}
