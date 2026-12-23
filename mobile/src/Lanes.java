package studio.aipoint.mobile;

import android.graphics.*;
import android.view.*;
import java.util.Locale;

final class Lanes extends View {
    final Studio s;
    final boolean curve;
    final Paint p=new Paint(Paint.ANTI_ALIAS_FLAG);
    int point;
    double originalValue;
    float grabOffset;
    final Path plot=new Path();
    final double[] values={-1,-1,-1,-1,-1};
    final String[] captions=new String[5];
    int lastW,lastH;
    float current;
    short[] last;
    int[] peaks=new int[240];
    double oldOffset=Double.NaN,oldLength;
    Lanes(Studio owner,boolean speed){super(owner);s=owner;curve=speed;setBackground(s.card(Studio.PANEL));}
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
            for(double r=.5;r<=2;r+=.5)line(c,x(0),y(r),x(1),y(r),r==1?0xff626266:0xff343437,2);
            boolean changed=lastW!=getWidth()||lastH!=getHeight();
            for(int i=0;i<5;i++)if(values[i]!=t.speeds[i]){
                values[i]=t.speeds[i];captions[i]=String.format(Locale.US,"%.2f×",values[i]);changed=true;
            }
            if(changed){
                lastW=getWidth();lastH=getHeight();plot.reset();plot.moveTo(x(0),y(values[0]));
                for(int i=0;i<4;i++){
                    float a=x(i*.25f),b=x((i+1)*.25f),h=(b-a)/3;
                    plot.cubicTo(a+h,y(values[i]),b-h,y(values[i+1]),b,y(values[i+1]));
                }
            }
            p.setColor(Studio.BLUE);p.setStrokeWidth(s.dp(2));p.setStyle(Paint.Style.STROKE);
            c.drawPath(plot,p);p.setStyle(Paint.Style.FILL);
            for(int i=0;i<5;i++){
                float cy=y(t.speeds[i]),cx=x(i*.25);
                p.setColor(Studio.FG);c.drawCircle(cx,cy,s.dp(5),p);
                p.setColor(Studio.FG);c.drawText(captions[i],cx,cy-s.dp(8),p);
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
                    line(c,x(j/240.),mid-h,x(j/240.),mid+h,0xff48a7ff,2);
                }
                for(double hit:m.hits){
                    double u=(hit-m.offset)/t.length();
                    if(u>=0&&u<=1)line(c,x(u),6,x(u),getHeight()-6,0xffc7c7cc,s.dp(1));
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
        if(e.getAction()==MotionEvent.ACTION_DOWN){
            point=(int)Math.round(4*u);
            originalValue=curve?t.speeds[point]:t.hero;
            grabOffset=curve?e.getY()-y(originalValue):0;
            if(curve&&(Math.abs(grabOffset)>s.dp(14)||Math.abs(e.getX()-x(point*.25))>s.dp(22)))return false;
            s.pause();
            if(curve)return true;
        }
        if(e.getAction()==MotionEvent.ACTION_CANCEL){
            if(curve)t.speeds[point]=originalValue;else t.hero=originalValue;
            s.rebuild();return true;
        }
        if(curve){
            double val=2-1.5*(e.getY()-grabOffset-s.dp(22))/(getHeight()-s.dp(36));
            t.speeds[point]=Math.abs(val-originalValue)<.01?originalValue:
                Math.max(.5,Math.min(2,Math.round(val*20)/20.));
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
    boolean drawing,dragging;
    float ax,ay,x,y;
    Target(Studio owner){super(owner);s=owner;}
    @Override public boolean onTouchEvent(MotionEvent e){
        if(!drawing||s.busy||s.product==null)return false;
        int action=e.getActionMasked();
        if(action==MotionEvent.ACTION_CANCEL||e.getPointerCount()!=1){dragging=false;invalidate();return true;}
        float w=s.screen.getWidth(),h=s.screen.getHeight();
        if(w<=0||h<=0)return false;
        float u=(e.getX()-s.screen.getLeft())/w,v=(e.getY()-s.screen.getTop())/h;
        if(action==MotionEvent.ACTION_DOWN){
            if(u<0||u>1||v<0||v>1)return true;
            ax=u;ay=v;dragging=true;
        }
        if(!dragging)return true;
        x=Math.max(0,Math.min(1,u));y=Math.max(0,Math.min(1,v));
        if(action==MotionEvent.ACTION_UP){
            dragging=false;
            if(Math.abs(x-ax)*s.product.w<7||Math.abs(y-ay)*s.product.h<7)
                s.note("选框太小，请重新拖动，原跟踪已保留");
            else s.trackBox(new double[]{Math.min(ax,x),Math.min(ay,y),Math.abs(ax-x),Math.abs(ay-y)},s.pending,s.anchorIndex);
        }
        invalidate();return true;
    }
    @Override public void onDraw(Canvas c){
        if((s.busy&&!s.exporting)||s.product==null||(!drawing&&s.product.centers==null))return;
        float w=s.screen.getWidth(),h=s.screen.getHeight();
        c.translate(s.screen.getLeft(),s.screen.getTop());
        c.clipRect(0,0,w,h);
        RectF r;boolean weak=false;
        if(drawing){
            if(!dragging)return;
            r=new RectF(Math.min(ax,x)*w,Math.min(ay,y)*h,Math.max(ax,x)*w,Math.max(ay,y)*h);
        }else{
            if(s.position<s.timeline.start||s.position>=s.timeline.end)return;
            double u=s.ready?s.position*1000/s.ms:0;
            double[] pos=s.motion.sample(s.product.centers,u);
            double[] box=s.product.roi;
            float cx=(float)(pos[0]*w/s.motion.w),cy=(float)(pos[1]*h/s.motion.h);
            weak=pos[4]<.35;
            float dx=(float)(box[2]*w*.5*pos[2]),dy=(float)(box[3]*h*.5*pos[3]);
            r=new RectF(cx-dx,cy-dy,cx+dx,cy+dy);
            if(!s.raw&&s.data!=null)Render.transform(s.motion.sample(s.data,u),(int)w,(int)h).mapRect(r);
        }
        p.setColor(Studio.MINT);p.setStrokeWidth(s.dp(1.5f));p.setStyle(Paint.Style.STROKE);
        p.setColor(0xbfffffff);
        p.setStrokeWidth(s.dp(1));
        c.drawRoundRect(r,10,10,p);
        p.setStrokeWidth(s.dp(2.5f));p.setColor(weak?0xffff674c:0xffffd60a);
        p.setStrokeCap(Paint.Cap.ROUND);
        for(int i=0;i<4;i++){
            c.save();c.scale((i&1)==0?1:-1,(i&2)==0?1:-1,r.centerX(),r.centerY());
            float arm=Math.min(s.dp(10),Math.min(r.width(),r.height())/3);
            c.drawLine(r.left,r.top,r.left+arm,r.top,p);c.drawLine(r.left,r.top,r.left,r.top+arm,p);c.restore();
        }
    }
}
