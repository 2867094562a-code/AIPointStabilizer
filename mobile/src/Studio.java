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
    @Override public void onCreate(Bundle b){
        super.onCreate(b);
        getWindow().setStatusBarColor(BG);getWindow().setNavigationBarColor(BG);
        root=new LinearLayout(this);root.setOrientation(LinearLayout.VERTICAL);root.setPadding(dp(11),dp(4),dp(11),dp(8));root.setBackgroundColor(BG);
        setContentView(root);
        LinearLayout top=row(root,50);
        label(top,"AI Point",22,FG,true).setTypeface(Typeface.DEFAULT_BOLD);
        label(top,"CPU  /  0.5",11,MINT,false);
        add=button(top,"＋  导入视频",PANEL,v->pick());
        stage=new FrameLayout(this);stage.setBackground(card(0xff090a0e));
        root.addView(stage,new LinearLayout.LayoutParams(-1,0,1));
        screen=new TextureView(this);stage.addView(screen,new FrameLayout.LayoutParams(-1,-1,Gravity.CENTER));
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
        transport=button(line,"播放",PANEL,v->{if(ready){if(player.isPlaying())pause();else{if(player.getCurrentPosition()>=ms-60)player.seekTo(0);player.start();transport.setText("暂停");}}});
        clock=label(line,"0.00 / 0.00 s",13,FG,true);clock.setGravity(Gravity.CENTER);
        compare=button(line,"看原片",PANEL,v->{raw=!raw;compare.setText(raw?"看稳定":"看原片");apply();});
        seek=bar(row(root,32),1000,0,p->{if(ready)player.seekTo((long)ms*p/1000,MediaPlayer.SEEK_CLOSEST);});
        LinearLayout intro=row(root,30);
        label(intro,"防抖类型",15,FG,true).setTypeface(Typeface.DEFAULT_BOLD);
        level=label(intro,"强度 85%",13,DIM,false);
        for(int j=0;j<2;j++){
            LinearLayout r=row(root,44);
            for(int i=0;i<3;i++){final int id=3*j+i;types[id]=button(r,Motion.MODES[id],PANEL,v->{if(!busy)select(id);});}
        }
        strength=bar(row(root,36),100,85,n->{amount=n;select(mode);});
        status=label(row(root,42),"视频留在本机  ·  API 分析可选",12,MINT,true);
        LinearLayout foot=row(root,52);
        ai=button(foot,"✦  AI 推荐",PANEL,v->settings());save=button(foot,"导出视频  ↗",ACC,v->export());
        select(0);setBusy(false);root.post(tick);
    }
    void setBusy(boolean state){
        busy=state;add.setEnabled(!busy);strength.setEnabled(!busy);
        save.setEnabled(!busy&&data!=null);ai.setEnabled(!busy&&data!=null);
        save.setAlpha(save.isEnabled()?1:.48f);ai.setAlpha(ai.isEnabled()?1:.6f);
        if(busy)getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        else getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
    }
    void select(int id){
        mode=id;
        for(int j=0;j<types.length;j++)types[j].setBackground(card(j==id?ACC:PANEL));
        level.setText("强度 "+amount+"%");strength.setProgress(amount);
        if(motion!=null){
            data=motion.solve(mode,amount);
            double zoom=1;for(double[] a:data)zoom=Math.max(zoom,a[3]);
            status.setText(Motion.MODES[id]+"   ·   本机 CPU   ·   最大放大 "+Math.round(zoom*100)+"%");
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
        if(code!=21||res!=RESULT_OK||intent==null||intent.getData()==null)return;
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
                int n=Math.max(3,(int)Math.ceil(duration*.015));
                Motion m=null;
                try(Frames frames=new Frames(this,source,reader)){
                for(int i=0;i<n;i++){
                    if(Thread.currentThread().isInterrupted())return;
                    long time=(long)(duration-1)*1000*i/(n-1);
                    Bitmap image=frames.get(time,256,256);
                    if(image==null)throw new IOException("解码失败");
                    int w=image.getWidth(),h=image.getHeight();
                    if(Math.min(w,h)<48)throw new IOException("画面太窄");
                    if(m==null)m=new Motion(w,h);
                    int[] gray=new int[w*h];
                    image.getPixels(gray,0,w,0,0,w,h);
                    for(int k=0;k<gray.length;k++){int x=gray[k];gray[k]=((x>>16&255)+2*(x>>8&255)+(x&255))/4;}
                    m.add(gray);
                    if(i%3==0)note("本机 CPU 分析   "+(i+1)*100/n+"%     ·     可先播放原片");
                }
                }
                final Motion done=m;
                runOnUiThread(()->{motion=done;ms=duration;width=done.w;height=done.h;fit();select(mode);setBusy(false);});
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
            player.setOnCompletionListener(p->transport.setText("播放"));player.prepareAsync();
        }catch(Exception e){release();note("无法打开视频");}
    }
    void pause(){if(ready&&player.isPlaying())player.pause();transport.setText("播放");}
    void release(){ready=false;if(player!=null){player.release();player=null;}}
    void apply(){
        if(!ready||ms<=0)return;
        int t=player.getCurrentPosition();
        if(!seek.isPressed())seek.setProgress(t*1000/ms);
        clock.setText(String.format(Locale.US,"%.2f / %.2f s",t*.001,ms*.001));
        screen.setTransform(raw||data==null?new Matrix():Render.transform(motion.sample(data,(double)t/ms),screen.getWidth(),screen.getHeight()));
    }
    final Runnable tick=new Runnable(){public void run(){if(ready)apply();root.postDelayed(this,ready&&player.isPlaying()?16:120);}};
    @Override protected void onPause(){pause();super.onPause();}
    @Override protected void onDestroy(){root.removeCallbacks(tick);release();worker.shutdownNow();super.onDestroy();}

    void export(){
        if(data==null||busy)return;
        pause();setBusy(true);note("准备导出稳定视频…");
        worker.execute(()->{
            File temp=new File(getCacheDir(),"export-"+System.nanoTime()+".mp4");
            Uri dest=null;
            try{
                boolean audio=Render.export(this,src,temp,width,height,ms,motion,data,p->note("本机编码    "+p+"%    ·    24 fps"));
                if(Thread.currentThread().isInterrupted())return;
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
                fail("已保存到 Movies/AI Point   ·   "+(audio?"保留 AAC 原声":"无声"));
            }catch(Exception e){
                if(dest!=null)getContentResolver().delete(dest,null,null);
                fail("导出失败，检查剩余空间或换用 H.264 片源 · "+e.getClass().getSimpleName());
            }finally{temp.delete();}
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
        CheckBox see=new CheckBox(this);see.setText("附加 3 张画面缩略图");panel.addView(see);
        choice.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener(){
            public void onItemSelected(AdapterView<?> parent,View v,int i,long id){
                base.setText(Advisor.bases[i]);model.setText(Advisor.models[i]);key.setText("");
                base.setEnabled(i==4);see.setChecked(false);see.setEnabled(i!=3);
            }
            public void onNothingSelected(AdapterView<?> parent){}
        });
        TextView info=new TextView(this);info.setText("默认只发送时长与运动统计。请求由所选服务商计费。请核对地址和视觉模型能力。");panel.addView(info);
        ScrollView scroll=new ScrollView(this);scroll.addView(panel);
        new AlertDialog.Builder(this).setTitle("AI 防抖建议").setView(scroll).setNegativeButton("取消",null)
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
                        runOnUiThread(()->{
                            if(isDestroyed()||isFinishing())return;
                            setBusy(false);note("AI 建议已生成");
                            new AlertDialog.Builder(this).setTitle(Motion.MODES[a.mode]+"  ·  "+a.strength+"%")
                              .setMessage(a.why).setPositiveButton("应用",(d,x)->{amount=a.strength;select(a.mode);raw=false;compare.setText("看原片");})
                              .setNegativeButton("保留当前",null).show();
                        });
                    }catch(Exception e){
                        String why=e.getMessage();
                        fail(why!=null&&why.matches("HTTP [0-9]{3}")?why+"  请核对密钥和模型":"请求未完成，请检查网络、模型和返回格式");
                    }finally{try{r.release();}catch(Exception ignored){}}
                });
            }).show();
    }
}
