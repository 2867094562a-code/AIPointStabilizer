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
    static final int BG=0xff000000,PANEL=0xff1c1c1e,FG=0xfffafafa,DIM=0xffaeaeb2,ACC=0xff007aff,BLUE=0xff50abff,MINT=0xff65d9b6;
    LinearLayout tools,welcome;
    Film film;
    Preview screen;
    double position,startOutput;
    long origin;
    boolean playing,starting;
    Music groove;
    int generation,lastTenth=-1;
    LinearLayout root;
    FrameLayout stage;

    TextView status,clock,level,hint;
    Button transport,compare,save,add,ai;
    Button[] types=new Button[6];
    SeekBar strength;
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
    Toggle neural;
    Button roi;
    AudioTrack musicPlayer;



    boolean exporting;
    volatile boolean cancelExport;

    Motion motion;
    double[][] data;
    final ExecutorService worker=Executors.newSingleThreadExecutor();
    int dp(float d){return Math.round(d*getResources().getDisplayMetrics().density);}
    GradientDrawable card(int c){return round(c,10);}
    GradientDrawable round(int c,int radius){
        GradientDrawable g=new GradientDrawable();g.setCornerRadius(dp(radius));g.setColor(c);return g;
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
        b.setTextSize(13);b.setStateListAnimator(null);b.setSingleLine(true);b.setLetterSpacing(0);b.setTypeface(Typeface.create("sans-serif-medium",0));b.setTextColor(FG);b.setPadding(dp(7),0,dp(7),0);b.setMinWidth(0);b.setMinimumWidth(0);
        LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(0,-1,1);lp.setMargins(dp(3),dp(3),dp(3),dp(3));
        b.setForeground(new android.graphics.drawable.RippleDrawable(
            ColorStateList.valueOf(0x35ffffff),null,card(Color.WHITE)));
        line.addView(b,lp);b.setOnClickListener(fn);return b;
    }
    SeekBar bar(LinearLayout line,int max,int value,java.util.function.IntConsumer fn){
        SeekBar b=new SeekBar(this);b.setMax(max);b.setProgress(value);
        b.setProgressTintList(ColorStateList.valueOf(ACC));b.setThumbTintList(ColorStateList.valueOf(FG));
        line.addView(b,new LinearLayout.LayoutParams(0,-1,1));
        b.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener(){
            public void onProgressChanged(SeekBar bar,int p,boolean user){if(user)fn.accept(p);}
            public void onStartTrackingTouch(SeekBar b){}
            public void onStopTrackingTouch(SeekBar b){}
        });
        return b;
    }
    void page(int id){
        selectedPage=id;
        if(id!=0&&overlay!=null&&overlay.drawing)editBox();
        for(int i=0;i<3;i++){
            tabs[i].setBackground(card(i==id?0xff48484a:0));
            tabs[i].setTextColor(i==id?FG:DIM);
            panels[i].setVisibility(i==id?View.VISIBLE:View.GONE);
        }
        if(ready)apply();
    }
    void rebuild(){
        if(timeline==null)return;
        timeline.build();
        if(song!=null)song.align(timeline);
        double duration=timeline.length();
        cutText.setText(String.format(Locale.US,"原片 %.2f – %.2f s    ·    输出 %.2f s",timeline.start,timeline.end,duration));
        musicText.setText(String.format(Locale.US,"%s     高光 %.2f s   ·   输出 %.2f s",song==null?"原声":song.name,timeline.output(timeline.hero),duration));
        curve.invalidate();wave.invalidate();film.invalidate();
    }
    void sync(){
        if(timeline==null||busy)return;
        if(song==null)song=groove;
        if(song==null){note("配乐准备中");return;}
        double beat=song.align(timeline);rebuild();
        note(Double.isNaN(beat)?"未检测到强拍，尝试更换音乐":String.format(Locale.US,"已卡点    ·    配乐 %.3f s  →  成片 %.3f s",beat,timeline.output(timeline.hero)));
    }
    void jump(double seconds){
        if(ready){position=Math.max(0,Math.min(ms*.001,seconds));apply();}
    }
    void editCut(int which){
        if(!ready||busy||timeline==null)return;
        pause();
        double t=position;
        if(which==0)timeline.start=Math.min(t,timeline.end-.2);
        if(which==1)timeline.end=Math.max(t,timeline.start+.2);
        if(which==2){timeline.start=0;timeline.end=ms*.001;Arrays.fill(timeline.speeds,1);}
        rebuild();jump(timeline.start);note("上下拖动五个节点调速  ·  0.5 到 2 倍");
    }
    void chooseMusic(int kind){
        if(busy||timeline==null)return;
        pause();
        if(kind==2){pickFile(22,"audio/*");return;}
        song=kind==1?groove:null;
        rebuild();if(song!=null)sync();else note("使用片段原声");
    }
    int anchorIndex,proxyEdge=256;
    void editBox(){
        if(busy||!ready||product==null)return;
        pause();
        if(overlay.drawing){
            overlay.drawing=false;raw=false;comparison();
            select(mode);return;
        }
        double[] stamps=motion.stamps;
        double u=(position<timeline.start||position>=timeline.end?timeline.start:position)*1000/ms;
        anchorIndex=-1;
        for(int i=0;i<stamps.length;i++){
            double time=stamps[i]*ms*.001;
            if(time+1e-7<timeline.start||time>=timeline.end)continue;
            if(anchorIndex<0||Math.abs(stamps[i]-u)<Math.abs(stamps[anchorIndex]-u))anchorIndex=i;
        }
        if(anchorIndex<0){note("片段过短，找不到参考帧");return;}
        jump(stamps[anchorIndex]*ms*.001);
        raw=true;comparison();overlay.drawing=true;
        overlay.x=overlay.y=overlay.ax=overlay.ay=0;
        roi.setText("取消框选");screen.refresh();apply();
        note("当前帧拖框选商品，玻璃瓶请框住瓶盖");
    }
    void play(){
        if(!ready||busy||overlay.drawing||timeline==null)return;
        if(playing||starting){pause();return;}
        if(position<timeline.start||position>=timeline.end-.03)jump(timeline.start);
        final int ticket=++generation;
        startOutput=timeline.output(position);
        final int skip=(int)(startOutput*Music.RATE);
        Music m=song==null?screen.clip.audio:song;
        if(m==null){begin(null);return;}
        starting=true;
        Timeline t=timeline.copy();
        Music source=m.snapshot();
        worker.execute(()->{
            AudioTrack audio=null;
            try{
                short[] pcm=source.render(t);
                int n=pcm.length-skip;
                if(n>0){
                    audio=new AudioTrack(AudioManager.STREAM_MUSIC,Music.RATE,AudioFormat.CHANNEL_OUT_MONO,AudioFormat.ENCODING_PCM_16BIT,n*2,AudioTrack.MODE_STATIC);
                    if(audio.write(pcm,skip,n)!=n)throw new IOException();
                }
            }catch(Exception ex){if(audio!=null)audio.release();audio=null;}
            AudioTrack prepared=audio;
            runOnUiThread(()->{
                if(ticket!=generation||isDestroyed()){if(prepared!=null)prepared.release();return;}
                begin(prepared);
            });
        });
    }
    void begin(AudioTrack audio){
        musicPlayer=audio;
        starting=false;playing=true;transportIcon();
        if(audio!=null)try{audio.play();}catch(Exception ex){audio.release();musicPlayer=null;note("配乐预览暂时不可用");}
        origin=System.nanoTime();
        Choreographer.getInstance().postFrameCallback(tick);
    }
    void pause(){
        generation++;starting=false;
        if(playing){
            playing=false;Choreographer.getInstance().removeFrameCallback(tick);transportIcon();
            screen.invalidate();
        }
        if(musicPlayer!=null){musicPlayer.release();musicPlayer=null;}
    }
    void apply(){
        if(!ready||ms<=0||timeline==null)return;
        screen.invalidate();film.invalidate();
        if(!expanded&&(product.centers!=null||overlay.drawing))overlay.invalidate();
        if(!expanded&&selectedPage!=0){
            Lanes lane=selectedPage==1?curve:wave;
            lane.current=(float)position;lane.invalidate();
        }
        int tenth=(int)Math.round(position*10);
        if(tenth!=lastTenth||!playing){
            lastTenth=tenth;
            clock.setText(String.format(Locale.US,"%.1f / %.1f s",position,ms*.001));
        }
    }
    final Choreographer.FrameCallback tick=new Choreographer.FrameCallback(){
        public void doFrame(long now){
            if(!playing)return;
            double elapsed=Math.max(0,now-origin)*1e-9;
            double output=startOutput+elapsed;
            position=timeline.source(output);
            apply();
            if(output>=timeline.length()){pause();return;}
            Choreographer.getInstance().postFrameCallback(this);
        }
    };
    @Override protected void onPause(){pause();super.onPause();}
    @Override protected void onDestroy(){pause();worker.shutdownNow();super.onDestroy();}
    void pickFile(int which,String type){
        pause();startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType(type),which);
    }
    final class Sheet {
        final Dialog dialog=new Dialog(Studio.this,android.R.style.Theme_Material_Dialog_NoActionBar);
        final LinearLayout body=new LinearLayout(Studio.this);
        Sheet(String title){
            body.setOrientation(LinearLayout.VERTICAL);
            body.setPadding(dp(14),dp(10),dp(14),dp(16));body.setBackground(round(PANEL,22));
            LinearLayout head=row(body,46);
            label(head,title,18,FG,true).setTypeface(Typeface.DEFAULT_BOLD);
            Button cancel=button(head,"取消",0,v->dialog.dismiss());
            fixed(cancel,58,42);cancel.setTextSize(15);cancel.setTextColor(BLUE);
            dialog.setCanceledOnTouchOutside(true);
        }
        void detail(String text){
            TextView t=new TextView(Studio.this);t.setText(text);t.setTextColor(0xffccccd2);
            t.setTextSize(14);t.setLineSpacing(dp(3),1);t.setPadding(dp(6),dp(6),dp(6),dp(14));
            body.addView(t,-1,-2);
        }
        void action(String name,boolean primary,Runnable fn){
            Button b=button(row(body,53),name,primary?ACC:0xff303033,v->{dialog.dismiss();fn.run();});
            b.setTextSize(16);b.setTextColor(primary?FG:BLUE);
        }
        void show(){
            ScrollView scroll=new ScrollView(Studio.this);scroll.addView(body);
            dialog.setContentView(scroll);
            Window w=dialog.getWindow();
            w.setBackgroundDrawable(new android.graphics.drawable.ColorDrawable(Color.TRANSPARENT));
            w.setGravity(Gravity.BOTTOM);w.setDimAmount(.56f);
            w.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
            w.setWindowAnimations(android.R.style.Animation_InputMethod);
            dialog.show();
            w.setLayout(Math.min(root.getWidth()-dp(16),dp(520)),WindowManager.LayoutParams.WRAP_CONTENT);
        }
    }
    void aiMenu(){
        if(busy||timeline==null)return;
        pause();
        Sheet sheet=new Sheet("AI 剪辑");
        sheet.detail("根据画面和镜头运动，推荐商品锁定、防抖强度和变速曲线。");
        sheet.action("连接模型生成建议",true,()->settings());
        sheet.action("导入已有方案 JSON",false,()->pickFile(23,"*/*"));
        sheet.show();
    }
    void showPlan(Advisor a){
        if(isFinishing()||isDestroyed())return;
        setBusy(false);note("AI 方案已生成，确认后应用");
        String txt=a.why+String.format(Locale.US,"\n\n%s  ·  %d%%    %s\n剪辑 %.2f – %.2f s     高光 %.2f s\n速度 %s\n%s",Motion.MODES[a.mode],a.strength,product.centers!=null?"保留已有锁定":a.box==null?"":"使用 AI 商品框",a.start,a.end,a.hero,Arrays.toString(a.speeds),song==null?"套用内置 120 BPM 配乐并卡点":"按所选配乐卡点");
        Sheet sheet=new Sheet(a.product+" · AI 方案");
        sheet.detail(txt);
        sheet.action("应用方案",true,()->{
            if(expanded)expand();
            overlay.drawing=false;
            amount=a.strength;raw=false;comparison();
            timeline.start=a.start;timeline.end=a.end;timeline.hero=a.hero;timeline.speeds=a.speeds.clone();
            if(a.box!=null && product.centers==null){
                boolean lid=a.product.matches(".*[瓶罐盖].*");
                setBusy(true);note("正在锁定商品…");
                worker.execute(()->{
                    try{
                        product.track(a.box,lid);
                        runOnUiThread(()->{setBusy(false);select(a.mode);page(1);rebuild();sync();jump(timeline.start);});
                    }catch(Exception ex){fail("锁定失败，请重新框选");}
                });
                return;
            }
            select(a.mode);page(1);rebuild();sync();jump(timeline.start);
        });sheet.show();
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

    void icon(Button b,int glyph,int tint,int size){
        b.setCompoundDrawables(new Glyph(glyph,tint,dp(size)),null,null,null);
        b.setCompoundDrawablePadding(dp(4));
    }
    void fixed(View view,int width,int height){
        LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(dp(width),dp(height));
        lp.gravity=Gravity.CENTER_VERTICAL;view.setLayoutParams(lp);
    }
    void transportIcon(){
        transport.setCompoundDrawables(null,null,null,null);
        transport.setBackground(null);
        transport.setContentDescription(playing?"暂停":"播放");
        transport.setPadding(dp(9),0,0,0);
        icon(transport,playing?Glyph.PAUSE:Glyph.PLAY,FG,23);
    }
    void buildEditor(){
        root=new LinearLayout(this);root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(14),dp(2),dp(14),dp(7));root.setBackgroundColor(BG);setContentView(root);
        LinearLayout top=row(root,51);
        add=button(top,"导入",0,v->pick());add.setTextColor(BLUE);add.setTextSize(16);
        fixed(add,76,42);icon(add,Glyph.PLUS,BLUE,19);
        TextView title=label(top,"AI Point",17,FG,true);title.setGravity(Gravity.CENTER);title.setTypeface(Typeface.DEFAULT_BOLD);
        save=button(top,"导出",ACC,v->export());fixed(save,76,33);save.setBackground(round(ACC,18));
        save.setTextSize(14);icon(save,Glyph.UP,FG,16);
        stage=new FrameLayout(this);root.addView(stage,new LinearLayout.LayoutParams(-1,0,1));
        screen=new Preview(this);screen.setBackground(round(0xff060607,12));screen.setClipToOutline(true);
        stage.addView(screen,new FrameLayout.LayoutParams(-1,-1,Gravity.CENTER));
        overlay=new Target(this);stage.addView(overlay,new FrameLayout.LayoutParams(-1,-1));
        stage.addOnLayoutChangeListener((v,l,t,r,bot,a,c,d,e)->fit());
        welcome=new LinearLayout(this);welcome.setGravity(Gravity.CENTER);welcome.setOrientation(LinearLayout.VERTICAL);
        welcome.setBackground(round(PANEL,22));
        stage.addView(welcome,new FrameLayout.LayoutParams(-1,-1));
        TextView mark=new TextView(this);
        mark.setCompoundDrawables(null,new Glyph(0,BLUE,dp(60)),null,null);
        welcome.addView(mark);
        TextView headline=new TextView(this);headline.setText("导入一段视频");headline.setTextSize(22);
        headline.setGravity(Gravity.CENTER);headline.setTypeface(Typeface.DEFAULT_BOLD);headline.setPadding(0,dp(18),0,dp(6));headline.setTextColor(FG);welcome.addView(headline);
        hint=new TextView(this);hint.setText("选择 15 秒以内的短片，在本机稳定画面");
        hint.setTextColor(DIM);hint.setTextSize(13);hint.setGravity(Gravity.CENTER);welcome.addView(hint);
        LinearLayout action=row(welcome,80);action.setGravity(Gravity.CENTER);
        Button pick=button(action,"选择视频",ACC,v->pick());fixed(pick,138,42);pick.setBackground(round(ACC,22));pick.setTextSize(16);
        LinearLayout proxyRow=row(welcome,41);
        Button proxy=button(proxyRow,"跟踪代理  ·  标准 256 ▾",0,null);proxy.setTextColor(BLUE);
        proxy.setOnClickListener(v->{
            Sheet sheet=new Sheet("跟踪代理");
            sheet.detail("对下一次导入生效，导出仍使用原片。手机端使用较小的代理尺寸，电脑高精度跟踪请用局域网网页。");
            String[] names={"快速 192","标准 256","精细 384"};
            int[] sizes={192,256,384};
            for(int i=0;i<3;i++){final int k=i;
                sheet.action(names[k],proxyEdge==sizes[k],()->{
                    proxyEdge=sizes[k];proxy.setText("跟踪代理  ·  "+names[k]+" ▾");
                    title.setText("代理 "+proxyEdge+" ▾");
                });
            }
            sheet.show();
        });
        title.setOnClickListener(v->{if(!busy)proxy.performClick();});
        title.setText("代理 256 ▾");
        welcome.setOnClickListener(v->pick());
        tools=new LinearLayout(this);tools.setOrientation(LinearLayout.VERTICAL);
        root.addView(tools,new LinearLayout.LayoutParams(-1,-2));
        LinearLayout line=row(tools,43);
        transport=button(line,"",0,v->play());fixed(transport,40,43);transportIcon();
        clock=label(line,"0.00 / 0.00",12,FG,true);clock.setTypeface(Typeface.MONOSPACE);
        compare=button(line,"原片",0,v->{
            if(overlay.drawing||busy)return;
            raw=!raw;comparison();screen.refresh();apply();
        });fixed(compare,68,38);comparison();
        ai=button(line,"AI 剪辑",PANEL,v->aiMenu());fixed(ai,84,32);ai.setTextColor(BLUE);ai.setBackground(round(0xff142739,17));
        icon(ai,Glyph.STAR,BLUE,16);
        film=new Film(this);tools.addView(film,-1,dp(45));
        screen.setOnClickListener(v->expand());
        screen.setContentDescription("放大预览");
        editor=new LinearLayout(this);editor.setOrientation(LinearLayout.VERTICAL);tools.addView(editor,-1,-2);
        LinearLayout strip=row(editor,35);strip.setBackground(round(PANEL,10));
        LinearLayout.LayoutParams sl=(LinearLayout.LayoutParams)strip.getLayoutParams();sl.setMargins(0,dp(8),0,dp(4));
        for(int i=0;i<3;i++){
            final int id=i;
            tabs[i]=button(strip,new String[]{"防抖","变速","音乐"}[i],0,v->page(id));
            tabs[i].setTextSize(14);
            panels[i]=new LinearLayout(this);panels[i].setOrientation(LinearLayout.VERTICAL);
            editor.addView(panels[i],new LinearLayout.LayoutParams(-1,dp(158)));
        }
        LinearLayout modes=row(panels[0],79);
        String[] names={"手持","步行","跟拍","定机位","居中","推拉"};
        for(int i=0;i<6;i++){
            final int id=i;
            Button b=types[i]=button(modes,names[i],0,v->{if(!busy)select(id);});
            b.setTextSize(11);b.setPadding(0,0,0,0);b.setContentDescription(Motion.MODES[i]);
            b.setCompoundDrawablePadding(dp(4));b.setLayoutParams(new LinearLayout.LayoutParams(0,-1,1));
        }
        LinearLayout control=row(panels[0],34);
        label(control,"强度",13,FG,false);
        strength=bar(control,100,85,n->{if(!busy){amount=n;select(mode);}});
        level=label(control,"85%",13,BLUE,false);fixed(level,52,34);level.setGravity(Gravity.CENTER);
        LinearLayout intro=row(panels[0],45);
        roi=button(intro,"框选商品",PANEL,v->editBox());
        button(intro,"解除锁定",PANEL,v->{
            if(product!=null&&!busy){overlay.drawing=false;product.centers=null;raw=false;comparison();select(mode);}
        });
        cutText=label(row(panels[1],26),"上下拖动曲线节点设置倍率",12,DIM,true);
        curve=new Lanes(this,true);panels[1].addView(curve,-1,dp(88));
        LinearLayout cuts=row(panels[1],44);
        button(cuts,"设入点",PANEL,v->editCut(0));button(cuts,"设出点",PANEL,v->editCut(1));button(cuts,"重置",PANEL,v->editCut(2)).setTextColor(BLUE);
        musicText=label(row(panels[2],26),"点波形设高光",12,DIM,true);
        wave=new Lanes(this,false);panels[2].addView(wave,-1,dp(48));
        LinearLayout songs=row(panels[2],42);
        button(songs,"原声",PANEL,v->chooseMusic(0));button(songs,"120 BPM",PANEL,v->chooseMusic(1));button(songs,"本地音乐",PANEL,v->chooseMusic(2));
        LinearLayout beats=row(panels[2],42);
        button(beats,"当前设为高光",PANEL,v->{if(timeline!=null&&!busy&&ready){pause();timeline.hero=position;rebuild();sync();}});
        button(beats,"一键卡点",PANEL,v->{if(!busy){pause();sync();}}).setTextColor(BLUE);
        LinearLayout settings=row(root,35);
        status=label(settings,"1080p  ·  60 fps",11,DIM,true);status.setMaxLines(2);
        neural=new Toggle(this);neural.setChecked(true);settings.addView(neural,dp(85),-1);
        neural.setOnCheckedChangeListener((v,on)->note(on?"已开启神经网络补帧  ·  1080p60":"关闭补帧  ·  最近帧采样"));
        tools.setVisibility(View.GONE);
        page(0);select(0);setBusy(false);
    }
    boolean expanded;
    LinearLayout editor;
    int selectedPage;
    void expand(){
        if(!ready||busy||overlay.drawing)return;
        expanded=!expanded;
        editor.setVisibility(expanded?View.GONE:View.VISIBLE);
        overlay.setVisibility(expanded?View.INVISIBLE:View.VISIBLE);
        screen.setContentDescription(expanded?"收起预览":"放大预览");
        if(!expanded)apply();
    }
    @Override public void onBackPressed(){
        if(expanded&&!busy){expand();return;}
        if(exporting){note("请先完成或取消导出");return;}
        super.onBackPressed();
    }
    void comparison(){
        compare.setText(raw?"稳定":"原片");compare.setTextColor(raw?BLUE:FG);
        icon(compare,Glyph.COMPARE,raw?BLUE:FG,18);
    }
    @Override public void onCreate(Bundle state){
        super.onCreate(state);
        getWindow().setStatusBarColor(BG);getWindow().setNavigationBarColor(BG);
        buildEditor();
        worker.execute(()->{Music m=Music.groove();runOnUiThread(()->groove=m);});
    }
    void showPoster(Bitmap poster){
        runOnUiThread(()->{
            if(isDestroyed())return;
            screen.poster=poster;width=poster.getWidth();height=poster.getHeight();fit();screen.invalidate();
        });
    }
    void setBusy(boolean state){
        busy=state;add.setEnabled(!busy);strength.setEnabled(!busy);
        neural.setEnabled(!busy);save.setEnabled(exporting||(!busy&&data!=null));save.setText(exporting?"取消":"导出");save.setBackground(round(exporting?0xffdc3a35:ACC,18));ai.setEnabled(!busy&&data!=null);
        save.setAlpha(save.isEnabled()?1:.48f);ai.setAlpha(ai.isEnabled()?1:.6f);
        if(busy)getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        else getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
    }
    void select(int id){
        mode=id;
        if(types[0].getCompoundDrawables()[1]==null||!types[id].isSelected())for(int j=0;j<types.length;j++){
            types[j].setSelected(j==id);
            int tint=j==id?BLUE:DIM;
            types[j].setTextColor(tint);
            types[j].setCompoundDrawables(null,new Disc(j,tint,dp(38),j==id),null,null);
        }
        level.setText(amount+"%");strength.setProgress(amount);
        if(motion!=null){
            data=product.lock(motion.solve(mode,amount),amount);
            roi.setText(product.centers==null?"框选商品":"重新框选");
            roi.setTextColor(product.centers==null?FG:MINT);
            screen.refresh();overlay.invalidate();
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
        overlay.drawing=false;if(expanded)expand();
        page(0);timeline=null;product=null;song=null;overlay.drawing=false;overlay.invalidate();
        pause();position=0;ready=false;screen.reset(null);src=intent.getData();raw=false;comparison();data=null;motion=null;ms=0;
        welcome.setVisibility(View.GONE);tools.setVisibility(View.GONE);
        status.setText("正在读取视频…");setBusy(true);
        Uri source=src;
        worker.execute(()->{
            MediaMetadataRetriever reader=new MediaMetadataRetriever();
            try{
                reader.setDataSource(this,source);
                int duration=Integer.parseInt(reader.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION));
                if(duration>15000||duration<250)throw new IOException("请选择 0.25 到 15 秒的视频");
                Preview.Clip clip=Preview.build(this,source,reader,duration);
                runOnUiThread(()->{
                    if(isDestroyed())return;
                    motion=clip.motion;product=clip.product;ms=duration;timeline=new Timeline(ms*.001);
                    screen.reset(clip);ready=true;tools.setVisibility(View.VISIBLE);
                    rebuild();width=clip.w;height=clip.h;fit();select(mode);setBusy(false);apply();
                });
            }catch(Exception e){fail("分析失败，请选用 0.25–15 秒的兼容短片");}
            finally{try{reader.release();}catch(Exception ignored){}}
        });
    }
    void note(String s){runOnUiThread(()->status.setText(s));}
    void fail(String s){runOnUiThread(()->{setBusy(false);status.setText(s);if(!ready)welcome.setVisibility(View.VISIBLE);});}
    void export(){
        if(exporting){
            cancelExport=true;
            note("取消导出中…");return;
        }
        if(overlay.drawing){note("请先完成或取消框选");return;}
        if(data==null||busy)return;
        pause();boolean use=neural.isChecked();Timeline cut=timeline.copy();Music chosen=song==null?screen.clip.audio:song.snapshot();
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
        t.setSaveEnabled(false);t.setBackground(round(0xff303033,10));t.setPadding(dp(12),0,dp(12),0);
        LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,dp(44));lp.bottomMargin=dp(7);
        panel.addView(t,lp);return t;
    }
    void settings(){
        pause();
        LinearLayout panel=new LinearLayout(this);panel.setOrientation(LinearLayout.VERTICAL);panel.setPadding(dp(4),dp(6),dp(4),dp(12));
        Spinner choice=new Spinner(this);
        choice.setAdapter(new ArrayAdapter<String>(this,android.R.layout.simple_spinner_dropdown_item,Advisor.providers));panel.addView(choice);
        EditText base=input(panel,"HTTPS Base URL"),model=input(panel,"模型名"),key=input(panel,"API Key · 仅本次请求");
        key.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO);
        key.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_PASSWORD);
        CheckBox see=new CheckBox(this);see.setText("发送 7 张缩略图，识别商品与镜头");panel.addView(see);
        ModelStore store=new ModelStore(this);
        TextView info=new TextView(this);info.setTextColor(DIM);panel.addView(info);
        base.addTextChangedListener(new android.text.TextWatcher(){
            public void afterTextChanged(android.text.Editable e){key.setText("");}
            public void beforeTextChanged(CharSequence s,int start,int count,int after){}
            public void onTextChanged(CharSequence s,int start,int before,int count){}
        });
        choice.setSelection(store.active());
        choice.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener(){
            public void onItemSelected(AdapterView<?> parent,View v,int i,long id){
                base.setEnabled(i==4);see.setChecked(false);see.setEnabled(i!=3);
                try{
                    String[] saved=store.load(i);
                    base.setText(saved[0]);model.setText(saved[1]);key.setText(saved[2]);
                    info.setText("保存使用本机密钥库。默认只发统计，勾选后发送画面，可能产生费用。");
                }catch(Exception ex){
                    base.setText(Advisor.bases[i]);model.setText(Advisor.models[i]);key.setText("");
                    info.setText("无法解密，请重新填写并保存");
                }
            }
            public void onNothingSelected(AdapterView<?> parent){}
        });
        key.setHint("API Key");
        Sheet sheet=new Sheet("模型服务与 AI 剪辑");sheet.body.addView(panel);
        LinearLayout actions=row(sheet.body,48);
        button(actions,"保存配置",0xff303033,v->{
            String address=base.getText().toString().trim(),name=model.getText().toString().trim(),secret=key.getText().toString().trim();
            try{
                if(secret.isEmpty()||name.isEmpty()){info.setText("请填写模型和 API Key");return;}
                Advisor.endpoint(address);
                store.save(choice.getSelectedItemPosition(),address,name,secret);
                info.setText("已加密保存，下次自动载入");
            }catch(Exception ex){info.setText("保存失败，请检查 HTTPS 地址与系统密钥库");}
        });
        button(actions,"忘记配置",0xff303033,v->{
            int i=choice.getSelectedItemPosition();
            store.forget(i);base.setText(Advisor.bases[i]);model.setText(Advisor.models[i]);key.setText("");info.setText("已清除此服务的本机配置");
        });
        button(row(sheet.body,53),"发送分析",ACC,v->{
            String address=base.getText().toString().trim(),name=model.getText().toString().trim(),secret=key.getText().toString().trim();
            boolean visual=see.isChecked();
            if(secret.isEmpty()||address.isEmpty()||name.isEmpty()){info.setText("请填写地址、模型和 API Key");return;}
            try{Advisor.endpoint(address);}catch(Exception ex){info.setText("请检查 HTTPS 地址");return;}
            if(busy)return;
            setBusy(true);info.setText("正在请求模型建议…");note("正在请求模型建议…");
            worker.execute(()->{
                MediaMetadataRetriever r=new MediaMetadataRetriever();
                try{
                    if(visual)r.setDataSource(this,src);
                    Advisor a=Advisor.ask(address,name,secret,motion,visual?r:null,ms);
                    runOnUiThread(()->{
                        if(isDestroyed())return;
                        setBusy(false);
                        if(!sheet.dialog.isShowing()){note("已关闭建议窗口");return;}
                        sheet.dialog.dismiss();showPlan(a);
                    });
                }catch(Exception e){
                    String why=e.getMessage();
                    String msg=why!=null&&why.matches("HTTP [0-9]{3}")?why+" 请核对密钥和模型":"请求未完成，请检查网络、模型和返回格式";
                    runOnUiThread(()->{if(!isDestroyed()){setBusy(false);info.setText(msg);note(msg);}});
                }finally{try{r.release();}catch(Exception ignored){}}
            });
        });
        sheet.show();
    }
}
