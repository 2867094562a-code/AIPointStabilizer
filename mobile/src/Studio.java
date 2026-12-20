package studio.aipoint.mobile;

import android.app.*;
import android.content.*;
import android.content.res.ColorStateList;
import android.graphics.*;
import android.graphics.drawable.GradientDrawable;
import android.media.*;
import android.net.Uri;
import android.os.*;
import android.provider.MediaStore;
import android.text.InputType;
import android.view.*;
import android.widget.*;
import java.io.*;
import java.util.*;
import java.util.concurrent.*;

public final class Studio extends Activity {
    static final int BG=0xff111218,PANEL=0xff232531,FG=0xfff5f4fc,DIM=0xffadb0c1,ACC=0xff7459e7,MINT=0xff53e8b7;
    LinearLayout root;
    FrameLayout stage;
    TextureView screen;
    TextView status,clock,level,hint;
    Button transport,compare,save,add,ai;
    Button[] types=new Button[6];
    SeekBar seek,strength;
    int mode=0,amount=85,width=9,height=16,ms;
    boolean raw,ready,busy;
    Uri src;
    Timeline timeline;
    Music song;
    Product product;
    Target overlay;
    Button[] tabs=new Button[3];
    LinearLayout[] panels=new LinearLayout[3];
    TextView cutText,musicText;
    Lanes curve,wave;
    Switch neural;
    Button roi;
    AudioTrack musicPlayer;
    double lastRate;
    long lastPlay;

    boolean exporting;
    volatile boolean cancelExport;
    MediaPlayer player;
    Motion motion;
    double[][] data;
    final ExecutorService worker=Executors.newSingleThreadExecutor();
    int dp(float d){return Math.round(d*getResources().getDisplayMetrics().density);}
    GradientDrawable card(int c){
        GradientDrawable g=new GradientDrawable();g.setCornerRadius(dp(10));g.setColor(c);return g;
    }
    LinearLayout row(LinearLayout holder,int height){
        LinearLayout line=new LinearLayout(this);
        line.setGravity(Gravity.CENTER_VERTICAL);
        holder.addView(line,new LinearLayout.LayoutParams(-1,dp(height)));
        return line;
    }
    TextView label(LinearLayout parent,String s,int size,int color,boolean fill){
        TextView t=new TextView(this);t.setText(s);t.setTextSize(size);t.setTextColor(color);
        t.setGravity(Gravity.CENTER_VERTICAL);t.setPadding(dp(5),0,dp(5),0);
        parent.addView(t,new LinearLayout.LayoutParams(fill?0:-2,-1,fill?1:0));return t;
    }
    Button button(LinearLayout line,String name,int color,View.OnClickListener fn){
        Button b=new Button(this);b.setBackground(card(color));b.setAllCaps(false);b.setText(name);
        b.setTextSize(13);b.setTextColor(FG);b.setPadding(dp(7),0,dp(7),0);b.setMinWidth(0);b.setMinimumWidth(0);
        LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(0,-1,1);lp.setMargins(dp(3),dp(3),dp(3),dp(3));
        line.addView(b,lp);b.setOnClickListener(fn);return b;
    }
    SeekBar bar(LinearLayout line,int max,int value,java.util.function.IntConsumer fn){
        SeekBar b=new SeekBar(this);b.setMax(max);b.setProgress(value);
        b.setProgressTintList(ColorStateList.valueOf(ACC));b.setThumbTintList(ColorStateList.valueOf(0xffb2a1ff));
        line.addView(b,new LinearLayout.LayoutParams(0,-1,1));
        b.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener(){
            public void onProgressChanged(SeekBar bar,int p,boolean user){if(user)fn.accept(p);}
            public void onStartTrackingTouch(SeekBar b){}
            public void onStopTrackingTouch(SeekBar b){}
        });
        return b;
    }
    void page(int id){
        if(id!=0&&overlay!=null&&overlay.drawing)editBox();
        for(int i=0;i<3;i++){
            tabs[i].setBackground(card(i==id?0xff423666:PANEL));
            tabs[i].setTextColor(i==id?0xffded5ff:DIM);
            panels[i].setVisibility(i==id?View.VISIBLE:View.GONE);
        }
    }
    void rebuild(){
        if(timeline==null)return;
        timeline.build();
        if(song!=null)song.align(timeline);
        double duration=timeline.length();
        cutText.setText(String.format(Locale.US,"原片 %.2f – %.2f s    ·    输出 %.2f s",timeline.start,timeline.end,duration));
        musicText.setText(String.format(Locale.US,"%s     高光 %.2f s   ·   输出 %.2f s",song==null?"原声":song.name,timeline.output(timeline.hero),duration));
        curve.invalidate();wave.invalidate();
    }
    void sync(){
        if(timeline==null||busy)return;
        if(song==null)song=Music.groove();
        double beat=song.align(timeline);rebuild();
        note(Double.isNaN(beat)?"未检测到强拍，尝试更换音乐":String.format(Locale.US,"已卡点    ·    配乐 %.3f s  →  成片 %.3f s",beat,timeline.output(timeline.hero)));
    }
    void jump(double seconds){
        if(ready)player.seekTo(Math.max(0,Math.min(ms-1,(long)(seconds*1000))),MediaPlayer.SEEK_CLOSEST);
    }
    void editCut(int which){
        if(!ready||busy||timeline==null)return;
        pause();
        double t=player.getCurrentPosition()*.001;
        if(which==0)timeline.start=Math.min(t,timeline.end-.2);
        if(which==1)timeline.end=Math.max(t,timeline.start+.2);
        if(which==2){timeline.start=0;timeline.end=ms*.001;Arrays.fill(timeline.speeds,1);}
        rebuild();note("上下拖动五个节点调速  ·  0.5 到 2 倍");
    }
    void chooseMusic(int kind){
        if(busy||timeline==null)return;
        pause();
        if(kind==2){pickFile(22,"audio/*");return;}
        song=kind==1?Music.groove():null;
        rebuild();if(song!=null)sync();else note("使用片段原声");
    }
    void editBox(){
        if(busy||!ready||product==null)return;
        pause();jump(0);
        if(overlay.drawing){
            overlay.drawing=false;raw=false;compare.setText("看原片");
            select(mode);return;
        }
        raw=true;compare.setText("看稳定");overlay.drawing=true;
        overlay.x=overlay.y=overlay.ax=overlay.ay=0;
        roi.setText("取消框选");apply();
        note("首帧拖框选商品，玻璃瓶请框住瓶盖");
    }
    void play(){
        if(!ready||busy||overlay.drawing||timeline==null)return;
        if(player.isPlaying()){pause();return;}
        double pos=player.getCurrentPosition()*.001;
        if(pos<timeline.start||pos>=timeline.end-.06){pos=timeline.start;jump(pos);}
        player.setVolume(song==null?1:0,song==null?1:0);
        player.start();lastRate=0;lastPlay=SystemClock.elapsedRealtime();transport.setText("暂停");
        if(song!=null){
            try{
                short[] pcm=song.render(timeline);
                int skip=(int)(Music.RATE*timeline.output(pos));
                int n=pcm.length-skip;
                if(n>0){
                    musicPlayer=new AudioTrack(AudioManager.STREAM_MUSIC,Music.RATE,AudioFormat.CHANNEL_OUT_MONO,AudioFormat.ENCODING_PCM_16BIT,n*2,AudioTrack.MODE_STATIC);
                    musicPlayer.write(pcm,skip,n);musicPlayer.play();
                }
            }catch(Exception ex){note("配乐预览暂时不可用");}
        }
    }
    void pickFile(int which,String type){
        pause();startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType(type),which);
    }
    void aiMenu(){
        if(busy||timeline==null)return;
        pause();
        new AlertDialog.Builder(this).setTitle("AI 剪辑方案").setItems(new String[]{"连接模型生成建议","导入已有方案 JSON"},(d,i)->{
            if(i==0)settings();else pickFile(23,"*/*");
        }).show();
    }
    void showPlan(Advisor a){
        if(isFinishing()||isDestroyed())return;
        setBusy(false);note("AI 方案已生成，确认后应用");
        String txt=a.why+String.format(Locale.US,"\n\n%s  ·  %d%%    %s\n剪辑 %.2f – %.2f s     高光 %.2f s\n速度 %s\n%s",Motion.MODES[a.mode],a.strength,a.box==null?"":"锁定商品",a.start,a.end,a.hero,Arrays.toString(a.speeds),song==null?"套用内置 120 BPM 配乐并卡点":"按所选配乐卡点");
        new AlertDialog.Builder(this).setTitle(a.product+"  ·  AI 方案").setMessage(txt).setPositiveButton("应用方案",(d,x)->{
            overlay.drawing=false;
            amount=a.strength;raw=false;compare.setText("看原片");
            timeline.start=a.start;timeline.end=a.end;timeline.hero=a.hero;timeline.speeds=a.speeds.clone();
            product.centers=null;
            if(a.box!=null){
                boolean lid=a.product.matches(".*[瓶罐盖].*");
                product.track(a.box,lid);
            }
            select(a.mode);page(1);rebuild();sync();jump(timeline.start);
        }).setNegativeButton("保留当前",null).show();
    }
    void fileResult(Uri uri,int which){
        setBusy(true);note("正在读取…");
        worker.execute(()->{
            try{
                if(which==22){
                    Music m=Music.read(this,uri,false);
                    runOnUiThread(()->{song=m;setBusy(false);sync();});return;
                }
                ByteArrayOutputStream bytes=new ByteArrayOutputStream();
                try(InputStream in=getContentResolver().openInputStream(uri)){
                    byte[] buf=new byte[4096];
                    for(int n;(n=in.read(buf))>=0;){
                        if(bytes.size()+n>16384)throw new IOException("文件太大");
                        bytes.write(buf,0,n);
                    }
                }
                Advisor a=Advisor.parse(bytes.toString("UTF-8"));a.checkDuration(ms*.001);
                runOnUiThread(()->showPlan(a));
            }catch(Exception ex){fail(which==22?"无法解码配乐":"请选用对应片段的方案 JSON");}
        });
    }

    @Override public void onCreate(Bundle b){
        super.onCreate(b);
        getWindow().setStatusBarColor(BG);getWindow().setNavigationBarColor(BG);
        root=new LinearLayout(this);root.setOrientation(LinearLayout.VERTICAL);root.setPadding(dp(11),dp(4),dp(11),dp(8));root.setBackgroundColor(BG);
        setContentView(root);
        LinearLayout top=row(root,50);
        label(top,"AI Point",22,FG,true).setTypeface(Typeface.DEFAULT_BOLD);
        label(top,"CPU  /  0.6",11,MINT,false);
        add=button(top,"＋  导入视频",PANEL,v->pick());
        stage=new FrameLayout(this);stage.setBackground(card(0xff090a0e));
        root.addView(stage,new LinearLayout.LayoutParams(-1,0,1));
        screen=new TextureView(this);stage.addView(screen,new FrameLayout.LayoutParams(-1,-1,Gravity.CENTER));
        overlay=new Target(this);stage.addView(overlay,new FrameLayout.LayoutParams(-1,-1));
        hint=new TextView(this);hint.setText("＋\n选择一段短视频\n\n本机分析  ·  最长 15 秒");
        hint.setTextColor(DIM);hint.setTextSize(16);hint.setGravity(Gravity.CENTER);stage.addView(hint);hint.setOnClickListener(v->pick());
        stage.addOnLayoutChangeListener((v,l,t,r,bot,a,c,d,e)->fit());
        screen.setSurfaceTextureListener(new TextureView.SurfaceTextureListener(){
            public void onSurfaceTextureAvailable(SurfaceTexture s,int w,int h){open();}
            public void onSurfaceTextureSizeChanged(SurfaceTexture s,int w,int h){}
            public boolean onSurfaceTextureDestroyed(SurfaceTexture s){release();return true;}
            public void onSurfaceTextureUpdated(SurfaceTexture s){}
        });
        LinearLayout line=row(root,42);
        transport=button(line,"播放",PANEL,v->play());
        clock=label(line,"0.00 / 0.00 s",12,FG,true);clock.setGravity(Gravity.CENTER);
        compare=button(line,"看原片",PANEL,v->{if(overlay.drawing)return;raw=!raw;compare.setText(raw?"看稳定":"看原片");apply();});
        seek=bar(row(root,29),1000,0,p->{if(ready&&!overlay.drawing){pause();jump(ms*.001*p/1000);}});
        LinearLayout strip=row(root,42);
        for(int i=0;i<3;i++){
            final int id=i;
            tabs[i]=button(strip,new String[]{"防抖锁定","曲线变速","音乐卡点"}[i],PANEL,v->page(id));
            panels[i]=new LinearLayout(this);panels[i].setOrientation(LinearLayout.VERTICAL);
            root.addView(panels[i],new LinearLayout.LayoutParams(-1,dp(168)));
        }
        LinearLayout intro=row(panels[0],43);
        roi=button(intro,"框选商品",PANEL,v->editBox());
        button(intro,"解除锁定",PANEL,v->{
            if(product!=null&&!busy){overlay.drawing=false;product.centers=null;raw=false;compare.setText("看原片");select(mode);}
        });
        level=label(intro,"强度 85%",12,DIM,false);
        for(int j=0;j<2;j++){
            LinearLayout r=row(panels[0],44);
            for(int i=0;i<3;i++){final int id=3*j+i;types[id]=button(r,Motion.MODES[id],PANEL,v->{if(!busy)select(id);});}
        }
        strength=bar(row(panels[0],36),100,85,n->{amount=n;select(mode);});
        cutText=label(row(panels[1],30),"上下拖动曲线节点设置倍率",12,DIM,true);
        curve=new Lanes(this,true);panels[1].addView(curve,-1,dp(91));
        LinearLayout cuts=row(panels[1],45);
        button(cuts,"设入点",PANEL,v->editCut(0));button(cuts,"设出点",PANEL,v->editCut(1));
        button(cuts,"重置",PANEL,v->editCut(2));
        musicText=label(row(panels[2],28),"点波形设高光",12,DIM,true);
        wave=new Lanes(this,false);panels[2].addView(wave,-1,dp(54));
        LinearLayout songs=row(panels[2],42);
        button(songs,"原声",PANEL,v->chooseMusic(0));button(songs,"120 BPM",PANEL,v->chooseMusic(1));button(songs,"本地音乐",PANEL,v->chooseMusic(2));
        LinearLayout beats=row(panels[2],43);
        button(beats,"当前设为高光",PANEL,v->{if(timeline!=null&&!busy&&ready){pause();timeline.hero=player.getCurrentPosition()*.001;rebuild();sync();}});
        button(beats,"一键卡点",PANEL,v->{if(!busy){pause();sync();}});
        LinearLayout settings=row(root,37);
        neural=new Switch(this);neural.setText("RIFE  ");neural.setChecked(true);neural.setTextSize(12);neural.setTextColor(FG);
        settings.addView(neural);
        status=label(settings,"本机处理  ·  最长 15 秒",11,MINT,true);
        LinearLayout foot=row(root,51);
        ai=button(foot,"✦  AI 剪辑",PANEL,v->aiMenu());save=button(foot,"导出 1080P 60",ACC,v->export());
        page(0);
        select(0);setBusy(false);root.post(tick);
    }
    void setBusy(boolean state){
        busy=state;add.setEnabled(!busy);strength.setEnabled(!busy);
        neural.setEnabled(!busy);save.setEnabled(exporting||(!busy&&data!=null));save.setText(exporting?"取消导出":"导出 1080P 60");ai.setEnabled(!busy&&data!=null);
        save.setAlpha(save.isEnabled()?1:.48f);ai.setAlpha(ai.isEnabled()?1:.6f);
        if(busy)getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        else getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
    }
    void select(int id){
        mode=id;
        for(int j=0;j<types.length;j++)types[j].setBackground(card(j==id?ACC:PANEL));
        level.setText("强度 "+amount+"%");strength.setProgress(amount);
        if(motion!=null){
            data=product.lock(motion.solve(mode,amount),amount);
            roi.setText(product.centers==null?"框选商品":"重新框选");
            roi.setTextColor(product.centers==null?FG:MINT);
            overlay.invalidate();
            double zoom=1;for(double[] a:data)zoom=Math.max(zoom,a[3]);
            status.setText((product.centers==null?Motion.MODES[id]:product.quality<.6?"跟踪较弱，建议重框":"商品已锁定")+"  ·  放大 "+Math.round(zoom*100)+"%");
            apply();
        }
    }
    void fit(){
        if(stage.getWidth()<1||stage.getHeight()<1)return;
        double factor=Math.min((double)stage.getWidth()/width,(double)stage.getHeight()/height);
        int w=Math.max(1,(int)Math.round(width*factor)),h=Math.max(1,(int)Math.round(height*factor));
        if(w!=screen.getLayoutParams().width||h!=screen.getLayoutParams().height)
            screen.setLayoutParams(new FrameLayout.LayoutParams(w,h,Gravity.CENTER));
    }
    void pick(){
        if(busy)return;pause();
        startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("video/*"),21);
    }
    @Override protected void onActivityResult(int code,int res,Intent intent){
        super.onActivityResult(code,res,intent);
        if(res!=RESULT_OK||intent==null||intent.getData()==null)return;
        if(code==22||code==23){fileResult(intent.getData(),code);return;}
        if(code!=21)return;
        page(0);timeline=null;product=null;song=null;overlay.drawing=false;overlay.invalidate();
        release();src=intent.getData();raw=false;compare.setText("看原片");data=null;motion=null;ms=0;
        hint.setVisibility(View.GONE);screen.setTransform(new Matrix());open();
        status.setText("正在读取视频…");setBusy(true);
        Uri source=src;
        worker.execute(()->{
            MediaMetadataRetriever reader=new MediaMetadataRetriever();
            try{
                reader.setDataSource(this,source);
                int duration=Integer.parseInt(reader.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION));
                if(duration>15000||duration<250)throw new IOException("请选择 0.25 到 15 秒的视频");
                int n=Math.max(3,(int)Math.ceil(duration*.030));
                Motion m=null;Product productData=null;
                try(Frames frames=new Frames(this,source,reader)){
                for(int i=0;i<n;i++){
                    if(Thread.currentThread().isInterrupted())return;
                    long time=(long)(duration-1)*1000*i/(n-1);
                    Bitmap image=frames.get(time,256,256);
                    if(image==null)throw new IOException("解码失败");
                    int w=image.getWidth(),h=image.getHeight();
                    if(Math.min(w,h)<48)throw new IOException("画面太窄");
                    if(m==null){m=new Motion(w,h);productData=new Product(w,h);}
                    int[] gray=new int[w*h];
                    image.getPixels(gray,0,w,0,0,w,h);
                    int[] color=gray.clone();
                    for(int k=0;k<gray.length;k++){int x=gray[k];gray[k]=((x>>16&255)+2*(x>>8&255)+(x&255))/4;}
                    m.add(gray);productData.add(color,m.latest);
                    if(i%3==0)note("本机 CPU 分析   "+(i+1)*100/n+"%     ·     可先播放原片");
                }
                }
                final Motion done=m;final Product analyzed=productData;
                runOnUiThread(()->{motion=done;product=analyzed;ms=duration;timeline=new Timeline(ms*.001);rebuild();width=done.w;height=done.h;fit();select(mode);setBusy(false);});
            }catch(Exception e){fail("分析失败，请选用 0.25–15 秒的兼容短片");}
            finally{try{reader.release();}catch(Exception ignored){}}
        });
    }
    void note(String s){runOnUiThread(()->status.setText(s));}
    void fail(String s){runOnUiThread(()->{setBusy(false);status.setText(s);});}
    void open(){
        if(src==null||!screen.isAvailable()||player!=null)return;
        try{
            player=new MediaPlayer();player.setDataSource(this,src);
            Surface surface=new Surface(screen.getSurfaceTexture());player.setSurface(surface);surface.release();
            player.setOnPreparedListener(p->{ready=true;ms=p.getDuration();
                if(motion==null){width=Math.max(1,p.getVideoWidth());height=Math.max(1,p.getVideoHeight());}
                fit();p.seekTo(0,MediaPlayer.SEEK_CLOSEST);});
            player.setOnErrorListener((p,x,y)->{release();note("播放器不支持此编码");return true;});
            player.setOnCompletionListener(p->pause());player.prepareAsync();
        }catch(Exception e){release();note("无法打开视频");}
    }
    void pause(){
        if(ready&&player.isPlaying())player.pause();
        if(musicPlayer!=null){musicPlayer.release();musicPlayer=null;}
        transport.setText("播放");
    }
    void release(){ready=false;if(player!=null){player.release();player=null;}}
    void apply(){
        if(!ready||ms<=0||screen.getWidth()==0||screen.getHeight()==0)return;
        int t=player.getCurrentPosition();
        if(timeline!=null&&player.isPlaying()){
            if(t*.001>=timeline.end-.005&&SystemClock.elapsedRealtime()-lastPlay>250){pause();}
            else{
                double rate=timeline.speed(t*.001);
                if(Math.abs(lastRate-rate)>.035){
                    try{player.setPlaybackParams(new PlaybackParams().setSpeed((float)rate));}
                    catch(Exception ignored){}
                    lastRate=rate;
                }
            }
        }
        overlay.invalidate();
        if(timeline!=null){curve.current=wave.current=t*.001f;curve.invalidate();wave.invalidate();}
        if(!seek.isPressed())seek.setProgress(t*1000/ms);
        clock.setText(String.format(Locale.US,"%.2f / %.2f s",t*.001,ms*.001));
        screen.setTransform(raw||data==null?new Matrix():Render.preview(motion.sample(data,(double)t/ms),screen.getWidth(),screen.getHeight()));
    }
    final Runnable tick=new Runnable(){public void run(){if(ready)apply();root.postDelayed(this,ready&&player.isPlaying()?16:120);}};
    @Override protected void onPause(){pause();super.onPause();}
    @Override protected void onDestroy(){root.removeCallbacks(tick);release();worker.shutdownNow();super.onDestroy();}

    void export(){
        if(exporting){
            cancelExport=true;
            note("取消导出中…");return;
        }
        if(overlay.drawing){note("请先完成或取消框选");return;}
        if(data==null||busy)return;
        pause();boolean use=neural.isChecked();Timeline cut=timeline.copy();Music chosen=song;
        cancelExport=false;exporting=true;setBusy(true);note("准备导出稳定视频…");
        worker.submit(()->{
            File temp=new File(getCacheDir(),"export-"+System.nanoTime()+".mp4");
            Uri dest=null;
            try{
                Music soundtrack=chosen;
                if(soundtrack==null){
                    try{soundtrack=Music.read(this,src,true);}catch(Exception ignored){}
                }
                int mixed=Render.export(this,src,temp,width,height,ms,motion,data,cut,soundtrack,use,
                    (p,n)->{if(cancelExport)throw new CancellationException();note("导出 "+p+"%    ·    RIFE "+n+" 帧");});
                if(cancelExport||Thread.currentThread().isInterrupted())throw new InterruptedException();
                ContentValues v=new ContentValues();
                v.put(MediaStore.MediaColumns.DISPLAY_NAME,"AI-Point-"+System.currentTimeMillis()+".mp4");
                v.put(MediaStore.MediaColumns.MIME_TYPE,"video/mp4");
                v.put(MediaStore.MediaColumns.RELATIVE_PATH,"Movies/AI Point");
                v.put(MediaStore.MediaColumns.IS_PENDING,1);
                dest=getContentResolver().insert(MediaStore.Video.Media.EXTERNAL_CONTENT_URI,v);
                if(dest==null)throw new IOException();
                try(FileInputStream in=new FileInputStream(temp); OutputStream out=getContentResolver().openOutputStream(dest)){
                    byte[] buf=new byte[65536];int n;while((n=in.read(buf))>=0)out.write(buf,0,n);
                }
                v.clear();v.put(MediaStore.MediaColumns.IS_PENDING,0);getContentResolver().update(dest,v,null,null);
                note("已保存 "+cut.count()+" 帧  ·  RIFE "+mixed+" 帧"+(soundtrack==null?"  无声":""));
            }catch(Exception e){
                if(dest!=null)try{getContentResolver().delete(dest,null,null);}catch(Exception ignored){}
                note(e instanceof InterruptedException||e instanceof CancellationException?"已取消导出":"导出失败 · "+e.getClass().getSimpleName());
            }finally{temp.delete();runOnUiThread(()->{exporting=false;setBusy(false);});}
        });
    }
    EditText input(LinearLayout panel,String title){
        EditText t=new EditText(this);t.setHint(title);t.setTextSize(14);t.setSingleLine(true);
        t.setSaveEnabled(false);panel.addView(t);return t;
    }
    void settings(){
        pause();
        LinearLayout panel=new LinearLayout(this);panel.setOrientation(LinearLayout.VERTICAL);panel.setPadding(dp(18),dp(6),dp(18),0);
        Spinner choice=new Spinner(this);
        choice.setAdapter(new ArrayAdapter<String>(this,android.R.layout.simple_spinner_dropdown_item,Advisor.providers));panel.addView(choice);
        EditText base=input(panel,"HTTPS Base URL"),model=input(panel,"模型名"),key=input(panel,"API Key · 仅本次请求");
        key.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO);
        key.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_PASSWORD);
        CheckBox see=new CheckBox(this);see.setText("发送 7 张缩略图，识别商品与镜头");panel.addView(see);
        choice.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener(){
            public void onItemSelected(AdapterView<?> parent,View v,int i,long id){
                base.setText(Advisor.bases[i]);model.setText(Advisor.models[i]);key.setText("");
                base.setEnabled(i==4);see.setChecked(false);see.setEnabled(i!=3);
            }
            public void onNothingSelected(AdapterView<?> parent){}
        });
        TextView info=new TextView(this);info.setText("勾选上方选项才会发送画面。默认只发时长与运动统计。请核对地址和模型，服务商可能收费。");panel.addView(info);
        ScrollView scroll=new ScrollView(this);scroll.addView(panel);
        new AlertDialog.Builder(this).setTitle("AI 防抖与剪辑").setView(scroll).setNegativeButton("取消",null)
            .setPositiveButton("发送分析",(dialog,which)->{
                String address=base.getText().toString().trim(),name=model.getText().toString().trim(),secret=key.getText().toString().trim();
                key.setText("");boolean visual=see.isChecked();
                if(secret.isEmpty()||address.isEmpty()||name.isEmpty()){note("请填写地址、模型和 API Key");return;}
                setBusy(true);note("正在请求防抖建议…");
                worker.execute(()->{
                    MediaMetadataRetriever r=new MediaMetadataRetriever();
                    try{
                        if(visual)r.setDataSource(this,src);
                        Advisor a=Advisor.ask(address,name,secret,motion,visual?r:null,ms);
                        runOnUiThread(()->showPlan(a));
                    }catch(Exception e){
                        String why=e.getMessage();
                        fail(why!=null&&why.matches("HTTP [0-9]{3}")?why+"  请核对密钥和模型":"请求未完成，请检查网络、模型和返回格式");
                    }finally{try{r.release();}catch(Exception ignored){}}
                });
            }).show();
    }
}
