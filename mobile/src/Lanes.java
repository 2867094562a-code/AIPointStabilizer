package studio.aipoint.mobile;

import android.graphics.*;
import android.view.*;
import java.util.Locale;

final class Lanes extends View {
    final Studio s;
    final boolean curve;
    final Paint p=new Paint(Paint.ANTI_ALIAS_FLAG);
    int point;
    float current;
    short[] last;
    int[] peaks=new int[240];
    double oldOffset=Double.NaN,oldLength;
    Lanes(Studio owner,boolean speed){super(owner);s=owner;curve=speed;setBackground(s.card(0xff1c1d27));}
    float left(){return s.dp(19);}
    float len(){return getWidth()-2*left();}
    float y(double rate){return s.dp(22)+(getHeight()-s.dp(36))*(float)((2-rate)/1.5);}
    float x(double u){return left()+len()*(float)Math.max(0,Math.min(1,u));}
    void line(Canvas c,float x,float y,float xx,float yy,int color,float width){
        p.setColor(color);p.setStrokeWidth(width);c.drawLine(x,y,xx,yy,p);
    }
    @Override public void onDraw(Canvas c){
        Timeline t=s.timeline;
        p.setTextSize(s.dp(10));p.setTextAlign(Paint.Align.CENTER);
        if(t==null){p.setColor(Studio.DIM);c.drawText("先导入一段短片",getWidth()/2,getHeight()/2,p);return;}
        if(curve){
            for(double r=.5;r<=2;r+=.5)line(c,x(0),y(r),x(1),y(r),r==1?0xff52516c:0xff343644,2);
            float old=y(t.speeds[0]);
            for(int i=1;i<=160;i++){
                float next=y(t.speed(t.start+(t.end-t.start)*i/160));
                line(c,x((i-1)/160.),old,x(i/160.),next,0xffb5a5ff,s.dp(2));
                old=next;
            }
            for(int i=0;i<5;i++){
                float cy=y(t.speeds[i]),cx=x(i*.25);
                p.setColor(0xffb49aff);c.drawCircle(cx,cy,s.dp(5),p);
                p.setColor(Studio.FG);c.drawText(String.format(Locale.US,"%.2f×",t.speeds[i]),cx,cy-s.dp(8),p);
            }
        }else{
            Music m=s.song;
            if(m!=null){
                if(last!=m.pcm||oldOffset!=m.offset||oldLength!=t.length()){
                    oldOffset=m.offset;oldLength=t.length();last=m.pcm;
                    for(int j=0;j<peaks.length;j++){
                        int k=(int)((m.offset+j*t.length()/peaks.length)*Music.RATE),amp=0;
                        int end=Math.min(last.length,k+(int)(t.length()/peaks.length*Music.RATE));
                        for(int a=Math.max(0,k);a<end;a+=4)amp=Math.max(amp,Math.abs(last[a]));
                        peaks[j]=amp;
                    }
                }
                float mid=getHeight()*.51f;
                for(int j=0;j<peaks.length;j++){
                    float h=1+mid*.75f*(float)Math.sqrt(peaks[j]/32768.);
                    line(c,x(j/240.),mid-h,x(j/240.),mid+h,0xff44cca0,2);
                }
                for(double hit:m.hits){
                    double u=(hit-m.offset)/t.length();
                    if(u>=0&&u<=1)line(c,x(u),6,x(u),getHeight()-6,0xff9274eb,s.dp(1));
                }
            }else{
                p.setColor(Studio.DIM);c.drawText("原声随变速播放  ·  选择配乐开启卡点",getWidth()/2,getHeight()/2,p);
            }
            float high=x(t.output(t.hero)/t.length());
            line(c,high,0,high,getHeight(),0xffffbe65,s.dp(2));
            p.setColor(0xffffbe65);c.drawCircle(high,s.dp(7),s.dp(5),p);
        }
        float head=x(curve?(current-t.start)/(t.end-t.start):t.output(current)/t.length());
        line(c,head,0,head,getHeight(),0xbbe9edff,2);
    }
    @Override public boolean onTouchEvent(MotionEvent e){
        Timeline t=s.timeline;
        if(s.busy||t==null)return false;
        double u=Math.max(0,Math.min(1,(e.getX()-left())/len()));
        if(e.getAction()==MotionEvent.ACTION_DOWN){s.pause();point=(int)Math.round(4*u);}
        if(curve){
            double val=2-1.5*(e.getY()-s.dp(22))/(getHeight()-s.dp(36));
            t.speeds[point]=Math.max(.5,Math.min(2,Math.round(val*20)/20.));
        }else t.hero=t.source(u*t.length());
        s.rebuild();
        if(e.getAction()==MotionEvent.ACTION_UP){
            s.jump(curve?t.start+point*.25*(t.end-t.start):t.hero);
            if(!curve)s.sync();
        }
        return true;
    }
}

final class Target extends View {
    final Studio s;
    final Paint p=new Paint(Paint.ANTI_ALIAS_FLAG);
    boolean drawing;
    float ax,ay,x,y;
    Target(Studio owner){super(owner);s=owner;}
    @Override public boolean onTouchEvent(MotionEvent e){
        if(!drawing||s.busy||s.product==null)return false;
        x=Math.max(0,Math.min(1,(e.getX()-s.screen.getLeft())/s.screen.getWidth()));
        y=Math.max(0,Math.min(1,(e.getY()-s.screen.getTop())/s.screen.getHeight()));
        if(e.getAction()==MotionEvent.ACTION_DOWN){ax=x;ay=y;}
        if(e.getAction()==MotionEvent.ACTION_UP){
            if(Math.abs(x-ax)<.05||Math.abs(y-ay)<.04){s.note("选框太小，请重新拖动");}
            else{
                drawing=false;
                s.product.track(new double[]{Math.min(ax,x),Math.min(ay,y),Math.abs(ax-x),Math.abs(ay-y)},false);
                s.raw=false;s.compare.setText("看原片");s.amount=95;
                s.select(4);
            }
        }
        invalidate();return true;
    }
    @Override public void onDraw(Canvas c){
        if(s.product==null||(!drawing&&s.product.centers==null))return;
        float w=s.screen.getWidth(),h=s.screen.getHeight();
        c.translate(s.screen.getLeft(),s.screen.getTop());
        c.clipRect(0,0,w,h);
        RectF r;
        if(drawing){
            r=new RectF(Math.min(ax,x)*w,Math.min(ay,y)*h,Math.max(ax,x)*w,Math.max(ay,y)*h);
        }else{
            double u=s.ready?(double)s.player.getCurrentPosition()/s.ms:0;
            double[] pos=s.motion.sample(s.product.centers,u);
            double[] box=s.product.roi;
            float cx=(float)(pos[0]*w/s.motion.w),cy=(float)(pos[1]*h/s.motion.h);
            float dx=(float)(box[2]*w*.5),dy=(float)(box[3]*h*.5);
            r=new RectF(cx-dx,cy-dy,cx+dx,cy+dy);
            if(!s.raw&&s.data!=null)Render.preview(s.motion.sample(s.data,u),(int)w,(int)h).mapRect(r);
        }
        p.setColor(Studio.MINT);p.setStrokeWidth(s.dp(1.5f));p.setStyle(Paint.Style.STROKE);
        c.drawRoundRect(r,8,8,p);
    }
}
