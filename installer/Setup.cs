using System;
using System.IO;
using System.Diagnostics;
using System.Reflection;
using System.Linq;
using System.Collections.Generic;
using Microsoft.Win32;
using System.Security.Cryptography;
using System.Windows;
using System.Threading.Tasks;
#if !REMOVE
using System.IO.Compression;
using System.Windows.Controls;
using System.Windows.Markup;
using System.Windows.Media.Imaging;
#endif
[assembly:AssemblyVersion("0.11.1.0")]
[assembly:AssemblyProduct("AI Point Stabilizer")]
[assembly:AssemblyTitle("AI Point Stabilizer 0.11.1")]
static class Package {
    const string Product="AI Point Stabilizer", Version="0.11.1", Exe="AIPointStabilizer.exe", Remove="Uninstall.exe";
    const string Key=@"Software\Microsoft\Windows\CurrentVersion\Uninstall\AIPointStabilizer-0.11.1";
    static readonly Assembly Current=Assembly.GetExecutingAssembly();
    static Stream Read(string name){return Current.GetManifestResourceStream(name);}
    static string Checksum(string path){
        using(var file=File.OpenRead(path))using(var sha=SHA256.Create())
            return BitConverter.ToString(sha.ComputeHash(file)).Replace("-","");
    }
    static string Location(){
        using(var k=Registry.CurrentUser.OpenSubKey(Key))
            return k==null?null:k.GetValue("InstallLocation") as string;
    }
    static string Child(string root,string name){
        if(String.IsNullOrEmpty(name)||Path.IsPathRooted(name)||name.Contains(":")||name.Split('\\','/').Contains(".."))
            throw new InvalidDataException("安装文件路径无效");
        string full=Path.GetFullPath(Path.Combine(root,name));
        if(!full.StartsWith(root+"\\",StringComparison.OrdinalIgnoreCase))throw new InvalidDataException();
        return full;
    }
    static void Link(string root,Environment.SpecialFolder folder,bool add) {
        string path=Path.Combine(Environment.GetFolderPath(folder),Product+".lnk");
        if(!add&&!File.Exists(path))return;
        string target=Child(root,Exe);
        dynamic shell=Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
        dynamic link=shell.CreateShortcut(path);
        if(add){
            if(File.Exists(path)&&!String.Equals(Path.GetFileName(link.TargetPath),Exe,StringComparison.OrdinalIgnoreCase))return;
            link.TargetPath=target;link.WorkingDirectory=root;link.IconLocation=target+",0";link.Arguments="";link.Save();
        }else if(String.Equals(link.TargetPath,target,StringComparison.OrdinalIgnoreCase))File.Delete(path);
    }
    [STAThread]
    static int Main(string[] args){
        try{return Run(args);}
        catch(Exception e){
            if(!args.Contains("--quiet"))MessageBox.Show(e.Message,Product,MessageBoxButton.OK,MessageBoxImage.Error);
            else Console.Error.WriteLine(e.Message);
            return 1;
        }
    }
#if REMOVE
    // The running uninstaller is locked by Windows. Hand off only its own
    // verified temporary copy. No directory, command, or wildcard from the user.
    static void Cleanup(Process helper,string file,string hash){
        var info=new ProcessStartInfo(
            Path.Combine(Environment.SystemDirectory,@"WindowsPowerShell\v1.0\powershell.exe"),
            "-NoLogo -NoProfile -NonInteractive -Command -"){
                WorkingDirectory=Path.GetTempPath(),UseShellExecute=false,CreateNoWindow=true,
                WindowStyle=ProcessWindowStyle.Hidden,RedirectStandardInput=true
            };
        info.EnvironmentVariables["AI_POINT_HELPER_PID"]=helper.Id.ToString();
        info.EnvironmentVariables["AI_POINT_HELPER_NAME"]=Path.GetFileName(file);
        info.EnvironmentVariables["AI_POINT_HELPER_HASH"]=hash;
        using(var cleanup=Process.Start(info))
        using(var writer=cleanup.StandardInput)
        using(var reader=new StreamReader(Read("cleanup"))){
            writer.WriteLine(reader.ReadToEnd());
            writer.WriteLine();
        }
    }
    static int Run(string[] args){
        string root=Location();
        if(string.IsNullOrWhiteSpace(root)||root!=Path.GetFullPath(root)||Path.GetFileName(root).Length==0)return 2;
        string self=Child(root,Remove);
        if(!File.Exists(self)||Checksum(self)!=Checksum(Current.Location))return 3;
        bool quiet=args.Contains("--quiet");
        if(String.Equals(self,Current.Location,StringComparison.OrdinalIgnoreCase)){
            if(!quiet&&MessageBox.Show("卸载 AI Point Stabilizer 0.11.1？\n项目、素材、模型和用户配置会保留。",Product,MessageBoxButton.YesNo)!=MessageBoxResult.Yes)return 0;
            string helper=Path.Combine(Path.GetTempPath(),"AI-Point-"+Guid.NewGuid().ToString("N")+".exe");
            File.Copy(self,helper);
            string hash=Checksum(self);
            Process process;
            try{
                process=Process.Start(new ProcessStartInfo(helper,quiet?"--quiet":""){WorkingDirectory=Path.GetTempPath(),UseShellExecute=false});
            }catch{
                if(File.Exists(helper)&&Checksum(helper)==hash)File.Delete(helper);
                throw;
            }
            using(process)Cleanup(process,helper,hash);
            return 0;
        }
        if(!Path.GetFileName(Current.Location).StartsWith("AI-Point-"))return 4;
        Environment.CurrentDirectory=Path.GetTempPath();
        var files=new List<string>();
        using(var reader=new StreamReader(Read("manifest"))){
            string line;
            while((line=reader.ReadLine())!=null){
                string file=Child(root,line.Substring(65));
                if(!File.Exists(file))continue;
                for(string p=file;p!=Path.GetDirectoryName(root);p=Path.GetDirectoryName(p))
                    if((File.GetAttributes(p)&FileAttributes.ReparsePoint)!=0)throw new IOException("安装路径已更改，取消卸载");
                if(Checksum(file)==line.Substring(0,64))files.Add(file);
            }
        }
        if(files.Any(p=>p.EndsWith(Exe)))using(File.Open(Child(root,Exe),FileMode.Open,FileAccess.ReadWrite,FileShare.None)){}
        foreach(var path in files)File.Delete(path);
        Link(root,Environment.SpecialFolder.DesktopDirectory,false);
        Link(root,Environment.SpecialFolder.Programs,false);
        for(int i=0;i<30;i++){
            try{File.Delete(self);break;}catch(IOException){if(i==29)throw;System.Threading.Thread.Sleep(150);}
        }
        Registry.CurrentUser.DeleteSubKey(Key,false);
        var folders=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach(var path in files)
            for(string p=Path.GetDirectoryName(path);p!=root;p=Path.GetDirectoryName(p))folders.Add(p);
        folders.Add(root);
        foreach(var p in folders.OrderByDescending(a=>a.Length))try{Directory.Delete(p,false);}catch(IOException){}
        if(!quiet)MessageBox.Show("已卸载 AI Point Stabilizer 0.11.1。",Product);
        return 0;
    }
#else
    static Window window;
    static T Get<T>(string name) where T:class{return window.FindName(name) as T;}
    static string DefaultDir=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"Programs","AIPointStabilizer-"+Version);
    static bool Available(string tool){
        return (Environment.GetEnvironmentVariable("PATH")??"").Split(';').Any(d=>{
            try{return File.Exists(Path.Combine(d.Trim('"'),tool));}catch{return false;}
        });
    }
    static string Install(string path,bool desktop,Action<double> report,bool noLinks=false){
        string root=Path.GetFullPath(path.Trim()).TrimEnd('\\');
        if(root.Length<4||root.Length>164||root.StartsWith(@"\\")||!Path.IsPathRooted(path))throw new IOException("请选择本机磁盘中的新文件夹");
        if(Directory.Exists(root)||File.Exists(root))throw new IOException("该目录已存在，请指定一个新的安装目录。");
        if(Location()!=null&&File.Exists(Child(Location(),Exe)))throw new IOException("此版本已安装，请先在 Windows 设置中卸载此版本。");
        var created=new List<string>();
        string stage=root+".install-"+Guid.NewGuid().ToString("N").Substring(0,8);
        Directory.CreateDirectory(stage);
        try{
            using(var src=Read("app"))using(var zip=new ZipArchive(src,ZipArchiveMode.Read)){
                long total=zip.Entries.Sum(entry=>entry.Length),done=0;
                if(new DriveInfo(Path.GetPathRoot(stage)).AvailableFreeSpace<total+20000000)throw new IOException("磁盘剩余空间不足");
                foreach(var entry in zip.Entries){
                    if(String.IsNullOrEmpty(entry.Name))continue;
                    if(!entry.FullName.StartsWith("AIPointStabilizer/",StringComparison.Ordinal))throw new InvalidDataException();
                    string file=Child(stage,entry.FullName.Substring("AIPointStabilizer/".Length));
                    Directory.CreateDirectory(Path.GetDirectoryName(file));
                    using(var dst=new FileStream(file,FileMode.CreateNew,FileAccess.Write)){
                        created.Add(file);
                        using(var input=entry.Open())input.CopyTo(dst);
                    }
                    done+=entry.Length;report(95.0*done/total);
                }
            }
            using(var reader=new StreamReader(Read("manifest"))){
                string line;
                while((line=reader.ReadLine())!=null){
                    if(Checksum(Child(stage,line.Substring(65)))!=line.Substring(0,64))throw new IOException("安装包校验失败，请重新下载。");
                }
            }
            string remove=Child(stage,Remove);
            using(var src=Read("uninstaller"))using(var file=File.Create(remove)){created.Add(remove);src.CopyTo(file);}
            if(!File.Exists(Child(stage,Exe)))throw new InvalidDataException("缺少程序文件");
            Directory.Move(stage,root);
        }finally{
            foreach(string file in created)if(File.Exists(file))File.Delete(file);
            foreach(var dir in created.Select(Path.GetDirectoryName).Distinct().OrderByDescending(d=>d.Length))
                try{Directory.Delete(dir,false);}catch(IOException){}
            try{Directory.Delete(stage,false);}catch(IOException){}
        }
        string app=Child(root,Exe);
        using(var k=Registry.CurrentUser.CreateSubKey(Key)){
            k.SetValue("DisplayName",Product+" "+Version);
            k.SetValue("DisplayVersion",Version); k.SetValue("DisplayIcon",app);
            k.SetValue("InstallLocation",root); k.SetValue("Publisher","AI Point");
            k.SetValue("UninstallString","\""+Child(root,Remove)+"\"");
            k.SetValue("NoModify",1); k.SetValue("NoRepair",1);
        }
        if(!noLinks)Link(root,Environment.SpecialFolder.Programs,true);
        if(desktop)Link(root,Environment.SpecialFolder.DesktopDirectory,true);
        report(100);return app;
    }
    static int Run(string[] args){
        if(args.Length>=2&&args[0]=="--quiet"){Install(args[1],!args.Contains("--no-links"),x=>{},args.Contains("--no-links"));return 0;}
        using(var stream=Read("layout"))window=(Window)XamlReader.Load(stream);
        var icon=new BitmapImage();
        using(var source=Read("logo")){
            icon.BeginInit();icon.CacheOption=BitmapCacheOption.OnLoad;icon.StreamSource=source;icon.EndInit();
        }
        window.Icon=icon;Get<Image>("Brand").Source=icon;
        var folder=Get<TextBox>("Folder");folder.Text=DefaultDir;
        folder.TextChanged+=(o,e)=>folder.ToolTip=folder.Text;
        folder.ToolTip=folder.Text;
        if(args.Contains("--preview"))folder.Text=@"E:\Apps\AIPointStabilizer-0.11.1";
        var next=Get<Button>("Next");var cancel=Get<Button>("Cancel");var browse=Get<Button>("Browse");
        var check=Get<CheckBox>("Shortcut");var bar=Get<ProgressBar>("Bar");
        var state=Get<TextBlock>("State");
        using(var src=Read("app"))using(var zip=new ZipArchive(src,ZipArchiveMode.Read))
            Get<TextBlock>("Space").Text="需要 "+Math.Ceiling(zip.Entries.Sum(entry=>entry.Length)/1048576.0)+" MB";
        bool ff=Available("ffmpeg.exe")&&Available("ffprobe.exe");
        Get<TextBlock>("Dependency").Text=ff?"已检测到 FFmpeg 和 ffprobe，可用于视频导出。":"导出需安装 FFmpeg 和 ffprobe，并添加到 PATH。";
        state.Text="首次使用部分功能时会按需下载模型。";
        browse.Click+=(s,e)=>{
            using(var dialog=new System.Windows.Forms.FolderBrowserDialog()){
                dialog.Description="选择上级目录，安装程序会创建独立文件夹";
                if(dialog.ShowDialog()==System.Windows.Forms.DialogResult.OK)
                    folder.Text=Path.Combine(dialog.SelectedPath,"AIPointStabilizer-"+Version);
            }
        };
        bool busy=false;string installed=null;
        window.Closing+=(s,e)=>e.Cancel=busy;
        cancel.Click+=(s,e)=>window.Close();
        next.Click+=async (s,e)=>{
            if(installed!=null){Process.Start(new ProcessStartInfo(installed){WorkingDirectory=Path.GetDirectoryName(installed)});window.Close();return;}
            string dest=folder.Text;bool desktop=check.IsChecked==true;
            busy=true;next.IsEnabled=cancel.IsEnabled=folder.IsEnabled=browse.IsEnabled=check.IsEnabled=false;
            bar.Visibility=Visibility.Visible;state.Text="正在解压和校验文件…";
            var progress=new Progress<double>(value=>bar.Value=value);
            try{
                installed=await Task.Run(()=>Install(dest,desktop,value=>((IProgress<double>)progress).Report(value)));
                Get<TextBlock>("TitleText").Text="安装完成";
                Get<TextBlock>("Subtitle").Text="可从 Windows 开始菜单打开 AI Point。";
                next.Content="打开 AI Point";cancel.Content="完成";state.Text="";
            }catch(Exception ex){
                bar.Visibility=Visibility.Collapsed;
                state.Text=ex.Message;
                folder.IsEnabled=browse.IsEnabled=check.IsEnabled=true;
            }finally{next.IsEnabled=cancel.IsEnabled=true;busy=false;}
        };
        if(args.Length==2&&args[0]=="--preview"){
            window.Width=768;window.Height=476;window.ShowInTaskbar=false;window.Opacity=0;
            window.Loaded+=(s,e)=>{
                var panel=(FrameworkElement)window.Content;
                var bmp=new RenderTargetBitmap((int)panel.ActualWidth,(int)panel.ActualHeight,96,96,System.Windows.Media.PixelFormats.Pbgra32);
                bmp.Render(panel);
                var png=new PngBitmapEncoder();png.Frames.Add(BitmapFrame.Create(bmp));
                using(var f=File.Create(args[1]))png.Save(f);
                window.Dispatcher.BeginInvoke(new Action(()=>window.Close()));
            };
        }
        else if(SystemParameters.ClientAreaAnimation){
            window.Loaded+=(s,e)=>{
                var content=(FrameworkElement)window.Content;
                var fade=new System.Windows.Media.Animation.DoubleAnimation(.35,1,TimeSpan.FromMilliseconds(160)){
                    EasingFunction=new System.Windows.Media.Animation.CubicEase{
                        EasingMode=System.Windows.Media.Animation.EasingMode.EaseOut
                    }
                };
                content.BeginAnimation(UIElement.OpacityProperty,fade);
            };
        }
        window.ShowDialog();return 0;
    }
#endif
}
