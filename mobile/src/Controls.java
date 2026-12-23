package studio.aipoint.mobile;

import android.graphics.*;
import android.graphics.drawable.Drawable;
import android.view.*;
import android.widget.*;
import android.content.Context;
import android.util.AttributeSet;

/** Small resolution-independent line icons, drawn in 24-unit coordinates. */
class Glyph extends Drawable {
    static final int PLAY=6,PAUSE=7,PLUS=8,FOCUS=9,COMPARE=10,STAR=11,UP=12,LOCK=13;
    final int id;
    final Paint p=new Paint(Paint.ANTI_ALIAS_FLAG);
    final Path path=new Path();
    Glyph(int type,int color,int size){
        id=type;p.setColor(color);p.setStyle(Paint.Style.STROKE);
        p.setStrokeWidth(1.75f);p.setStrokeCap(Paint.Cap.ROUND);p.setStrokeJoin(Paint.Join.ROUND);
        setBounds(0,0,size,size);
    }
    void corners(Canvas c){
        for(int i=0;i<4;i++){
            path.reset();path.moveTo(3,8);path.lineTo(3,5);path.quadTo(3,3,5,3);path.lineTo(8,3);
            c.drawPath(path,p);c.rotate(90,12,12);
        }
    }
    void spark(Canvas c,float x,float y,float r){
        path.reset();path.moveTo(x,y-r);
        path.quadTo(x,y,x+r,y);path.quadTo(x,y,x,y+r);
        path.quadTo(x,y,x-r,y);path.quadTo(x,y,x,y-r);
        c.drawPath(path,p);
    }
    public void draw(Canvas c){
        Rect b=getBounds();c.save();c.translate(b.left,b.top);c.scale(b.width()/24f,b.height()/24f);
        path.reset();
        switch(id){
            case 0: corners(c);c.drawCircle(12,12,3,p);break;
            case 1:
                c.drawCircle(14,4,1.6f,p);
                path.moveTo(5,11);path.lineTo(8,8);path.lineTo(12,8);path.lineTo(10,14);path.lineTo(15,17);path.lineTo(15,22);
                path.moveTo(12,8);path.lineTo(16,12);path.lineTo(20,12);path.moveTo(10,14);path.lineTo(7,19);path.lineTo(4,20);c.drawPath(path,p);break;
            case 2:
                c.drawLine(3,12,21,12,p);for(int i=0;i<2;i++){c.drawLine(3,12,7,8,p);c.drawLine(3,12,7,16,p);c.rotate(180,12,12);}break;
            case 3: c.drawRoundRect(4,4,20,14,2,2,p);c.drawLine(12,14,12,21,p);c.drawLine(12,14,6,21,p);c.drawLine(12,14,18,21,p);break;
            case 4:
                path.moveTo(12,2);path.lineTo(21,7);path.lineTo(21,17);path.lineTo(12,22);path.lineTo(3,17);path.lineTo(3,7);path.close();
                path.moveTo(3,7);path.lineTo(12,12);path.lineTo(21,7);path.moveTo(12,12);path.lineTo(12,22);c.drawPath(path,p);break;
            case 5:
                for(int i=0;i<2;i++){c.drawLine(3,3,9,9,p);c.drawLine(9,4,9,9,p);c.drawLine(4,9,9,9,p);c.rotate(180,12,12);}
                c.drawLine(4,15,4,20,p);c.drawLine(4,20,9,20,p);c.drawLine(15,4,20,4,p);c.drawLine(20,4,20,9,p);break;
            case PLAY:p.setStyle(Paint.Style.FILL_AND_STROKE);path.moveTo(6,4);path.lineTo(20,12);path.lineTo(6,20);path.close();c.drawPath(path,p);break;
            case PAUSE:p.setStyle(Paint.Style.FILL);c.drawRoundRect(5,3,10,21,1,1,p);c.drawRoundRect(14,3,19,21,1,1,p);break;
            case PLUS:c.drawLine(4,12,20,12,p);c.drawLine(12,4,12,20,p);break;
            case FOCUS:corners(c);c.drawRoundRect(8,8,16,16,1,1,p);break;
            case COMPARE:c.drawRoundRect(2,5,22,19,3,3,p);c.drawLine(12,2,12,22,p);p.setStyle(Paint.Style.FILL);c.drawRect(13,6,20,18,p);p.setStyle(Paint.Style.STROKE);break;
            case STAR:p.setStyle(Paint.Style.FILL_AND_STROKE);spark(c,10,14,8);spark(c,19,5,3);break;
            case UP:path.moveTo(3,10);path.lineTo(3,19);path.quadTo(3,21,5,21);path.lineTo(19,21);path.quadTo(21,21,21,19);path.lineTo(21,10);
                path.moveTo(12,15);path.lineTo(12,2);path.moveTo(7,7);path.lineTo(12,2);path.lineTo(17,7);c.drawPath(path,p);break;
            case LOCK:c.drawRoundRect(5,10,19,21,3,3,p);c.drawArc(8,2,16,15,180,180,false,p);c.drawLine(12,14,12,17,p);break;
        }
        c.restore();
    }
    public void setAlpha(int alpha){p.setAlpha(alpha);}
    public void setColorFilter(ColorFilter f){p.setColorFilter(f);}
    public int getOpacity(){return PixelFormat.TRANSLUCENT;}
}

final class Film extends View {
    final Studio s;
    final Paint p=new Paint(Paint.ANTI_ALIAS_FLAG|Paint.FILTER_BITMAP_FLAG);
    final RectF area=new RectF();
    final Path crop=new Path();
    Film(Studio owner){super(owner);s=owner;setContentDescription("拖动浏览画面");}
    @Override public void onDraw(Canvas c){
        if(s.timeline==null||s.screen.clip==null)return;
        float w=getWidth(),h=getHeight(),pad=s.dp(4);
        area.set(pad,pad,w-pad,h-pad);
        crop.reset();crop.addRoundRect(area,s.dp(7),s.dp(7),Path.Direction.CW);
        c.save();c.clipPath(crop);
        c.drawBitmap(s.screen.clip.strip,null,area,p);
        p.setColor(0x99000000);
        float f=(w-2*pad)*1000/s.ms;
        c.drawRect(0,0,pad+f*(float)s.timeline.start,h,p);
        c.drawRect(pad+f*(float)s.timeline.end,0,w,h,p);
        c.restore();
        float x=pad+f*(float)s.position;
        p.setColor(0x69000000);c.drawRoundRect(x-s.dp(2.5f),0,x+s.dp(2.5f),h,6,6,p);
        p.setColor(Color.WHITE);c.drawRoundRect(x-s.dp(1.5f),0,x+s.dp(1.5f),h,6,6,p);
    }
    @Override public boolean onTouchEvent(MotionEvent e){
        if(!s.ready||s.busy||s.overlay.drawing)return false;
        if(e.getAction()==MotionEvent.ACTION_DOWN)s.pause();
        s.jump((e.getX()-s.dp(4))/(getWidth()-s.dp(8))*s.ms*.001);
        return true;
    }
}

final class Toggle extends CompoundButton {
    final Studio s;
    final Paint p=new Paint(Paint.ANTI_ALIAS_FLAG);
    Toggle(Studio owner){super(owner);s=owner;setButtonDrawable(null);setBackground(null);setContentDescription("RIFE 神经网络补帧");}
    @Override public void onDraw(Canvas c){
        float r=s.dp(12),y=getHeight()*.5f,x=getWidth()-s.dp(41);
        p.setColor(isChecked()?0xff30d158:0xff39393d);
        c.drawRoundRect(x,y-r,x+s.dp(41),y+r,r,r,p);
        p.setColor(Color.WHITE);c.drawCircle(isChecked()?getWidth()-r:x+r,y,r-s.dp(2),p);
        p.setTextSize(s.dp(11));p.setTextAlign(Paint.Align.RIGHT);c.drawText("RIFE",x-s.dp(6),y+s.dp(4),p);
    }
}

final class Disc extends Glyph {
    final boolean active;
    final Paint disk=new Paint(Paint.ANTI_ALIAS_FLAG);
    Disc(int type,int color,int size,boolean selected){
        super(type,color,size);active=selected;
    }
    @Override public void draw(Canvas c){
        Rect b=getBounds();float cx=b.exactCenterX(),cy=b.exactCenterY(),r=b.width()/2f;
        disk.setColor(active?(Studio.BG==0xffe5effb?0xffc5e1ff:0xff112d48):Studio.PANEL);c.drawCircle(cx,cy,r,disk);
        if(active){
            disk.setStyle(Paint.Style.STROKE);disk.setStrokeWidth(r*.075f);disk.setColor(Studio.BLUE);
            c.drawCircle(cx,cy,r-1,disk);disk.setStyle(Paint.Style.FILL);
        }
        c.save();c.scale(.57f,.57f,cx,cy);super.draw(c);c.restore();
    }
}

// Center the combined icon, gap and text instead of pinning the drawable to a fixed inset.
final class StudioButton extends Button {
    StudioButton(Context c){super(c);setGravity(Gravity.CENTER);setIncludeFontPadding(false);}
    @Override protected void onLayout(boolean changed,int l,int t,int r,int b){
        super.onLayout(changed,l,t,r,b);
        Drawable icon=getCompoundDrawables()[0];
        if(icon==null)return;
        int gap=length()>0?getCompoundDrawablePadding():0;
        int content=icon.getBounds().width()+gap+(int)Math.ceil(getPaint().measureText(getText().toString()));
        int pad=Math.max(0,(r-l-content)/2);
        if(getPaddingLeft()!=pad||getPaddingRight()!=pad)setPadding(pad,0,pad,0);
    }
}
