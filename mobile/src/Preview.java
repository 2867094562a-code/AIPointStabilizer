package studio.aipoint.mobile;

import android.graphics.*;
import android.media.MediaMetadataRetriever;
import android.net.Uri;
import android.view.*;
import java.io.*;
import java.nio.*;
import java.nio.channels.FileChannel;
import java.util.Arrays;

/** One sequential decode for analysis, thumbnails and scrubbing. Keep only two active frames. */
final class Preview extends View {
    static final class Clip {
        final long[] pts;
        final int ms;
        int w,h,bytes;
        Motion motion;
        Product product;
        ByteBuffer pixels;
        Music audio;
        Bitmap strip;
        Clip(long[] stamps,int duration){pts=stamps;ms=duration;}
        // Use the exact motion sample, with an independent cursor. A seek to
        // the nearest keyframe could reveal a discarded head or tail.
        Bitmap thumbnail(int sample)throws IOException{
            long us=Math.round(motion.stamps[sample]*ms*1000);
            int index=Arrays.binarySearch(pts,us);
            if(index<0)throw new IOException("无法定位保留段画面");
            ByteBuffer b=pixels.asReadOnlyBuffer();
            b.position(bytes*index);
            Bitmap frame=Bitmap.createBitmap(w,h,Bitmap.Config.ARGB_8888);
            frame.copyPixelsFromBuffer(b);
            return frame;
        }
    }
    static Clip build(Studio s,Uri src,MediaMetadataRetriever reader,int ms)throws Exception{
        long[] all=FrameTimes.read(s,src);
        int n=0;
        for(long us:all)if(n==0||us-all[n-1]>=15000)all[n++]=us;
        Clip clip=new Clip(Arrays.copyOf(all,n),ms);
        File file=File.createTempFile("preview-", ".tmp",s.getCacheDir());
        try(RandomAccessFile tmp=new RandomAccessFile(file,"rw");Frames frames=new Frames(s,src,reader)){
            // Unlink immediately. The OS releases storage on unmap or process exit.
            if(!file.delete())throw new IOException("无法创建缓存");
            long budget=Math.min(144L<<20,s.getCacheDir().getUsableSpace()/3);
            if(budget<20L<<20)throw new IOException("请清理手机存储空间");
            int max=Math.min(512,(int)Math.sqrt(budget/(4.*n)));
            Bitmap small=null;
            Paint scale=new Paint(Paint.FILTER_BITMAP_FLAG);
            double[] stamps=new double[n];
            int used=0;
            long prev=-100000;
            // Keep the extra motion samples only if the proxy fits a bounded
            // fraction of the heap, including features and colour descriptors.
            long allowance=Math.min(60L<<20,Runtime.getRuntime().maxMemory()/5);
            long interval=29500;
            Canvas thumbnails=null;
            for(int i=0;i<n;i++){
                if(Thread.currentThread().isInterrupted())throw new InterruptedException();
                long us=clip.pts[i];
                if(i==0){
                    Bitmap sample=reader.getScaledFrameAtTime(us,MediaMetadataRetriever.OPTION_CLOSEST,s.proxyEdge,s.proxyEdge);
                    if(sample==null)throw new IOException("无法读取视频");
                    int w=sample.getWidth(),h=sample.getHeight();
                    if(Math.min(w,h)<48)throw new IOException("画面太窄");
                    clip.motion=new Motion(w,h);clip.product=new Product(w,h);
                    if(n*(w*h*5L/4+10000)<=allowance)interval=15000;
                    small=Bitmap.createBitmap(w,h,Bitmap.Config.ARGB_8888);
                    max=Math.min(512,(int)Math.sqrt(budget/(4.05*n)*Math.max(w,h)/Math.min(w,h)));
                    clip.strip=Bitmap.createBitmap(1080,108,Bitmap.Config.ARGB_8888);
                    thumbnails=new Canvas(clip.strip);
                    s.showPoster(sample);
                }
                Bitmap frame=frames.get(us,max,max);
                if(frame==null)throw new IOException("视频解码失败");
                if(i==0){
                    clip.w=frame.getWidth();clip.h=frame.getHeight();clip.bytes=frame.getByteCount();
                    tmp.setLength((long)clip.bytes*n);
                    clip.pixels=tmp.getChannel().map(FileChannel.MapMode.READ_WRITE,0,(long)clip.bytes*n);
                }
                if(frame.getByteCount()!=clip.bytes)throw new IOException("片段尺寸变化");
                frame.copyPixelsToBuffer(clip.pixels);
                for(int j=0;j<12;j++)if(i==Math.round(j*(n-1)/11.)){
                    int a=clip.w/2,b=clip.h/2,r=Math.min(a,b);
                    thumbnails.drawBitmap(frame,new Rect(a-r,b-r,a+r,b+r),new Rect(j*90,0,j*90+90,108),scale);
                }
                if(us-prev>=interval||i==n-1){
                    prev=us;stamps[used++]=us/(ms*1000.);
                    int w=small.getWidth(),h=small.getHeight();
                    new Canvas(small).drawBitmap(frame,null,new Rect(0,0,w,h),scale);
                    int[] gray=new int[w*h];
                    small.getPixels(gray,0,w,0,0,w,h);
                    int[] color=gray.clone();
                    for(int k=0;k<gray.length;k++){
                        int x=gray[k];gray[k]=((x>>16&255)+2*(x>>8&255)+(x&255))/4;
                    }
                    clip.motion.add(gray);clip.product.add(color,clip.motion.latest);
                }
                if(i%12==0)s.note("正在分析画面  "+(i+1)*100/n+"%");
            }
            clip.motion.setTimes(Arrays.copyOf(stamps,used),ms);
            small.recycle();
        }finally{if(file.exists())file.delete();}
        try{clip.audio=Music.read(s,src,true);}catch(Exception ignored){}
        return clip;
    }

    final Studio s;
    final Paint paint=new Paint(Paint.ANTI_ALIAS_FLAG|Paint.FILTER_BITMAP_FLAG);
    final Bitmap[] pair=new Bitmap[2];
    final int[] ids={-1,-1};
    final Rect rect=new Rect(),bounds=new Rect();
    Bitmap temp,poster;
    Clip clip;
    Preview(Studio owner){super(owner);s=owner;}
    void reset(Clip data){
        clip=data;poster=null;
        if(temp!=null)temp.recycle();
        temp=null;
        for(int i=0;i<2;i++){
            pair[i]=null;
            if(data!=null)pair[i]=Bitmap.createBitmap(data.w,data.h,Bitmap.Config.ARGB_8888);
        }
        if(data!=null){
            rect.set(0,0,data.w,data.h);
            temp=Bitmap.createBitmap(data.w,data.h,Bitmap.Config.ARGB_8888);
        }
        refresh();
    }
    void refresh(){Arrays.fill(ids,-1);invalidate();}
    Bitmap at(int i){
        int k=i%2;
        if(ids[k]!=i){
            clip.pixels.position(clip.bytes*i);
            if(s.raw||s.data==null)pair[k].copyPixelsFromBuffer(clip.pixels);
            else{
                temp.copyPixelsFromBuffer(clip.pixels);
                double[] pose=s.motion.sample(s.data,clip.pts[i]/(clip.ms*1000.));
                Render.stabilize(temp,pair[k],Render.transform(pose,clip.w,clip.h),rect,paint);
            }
            ids[k]=i;
        }
        return pair[k];
    }
    @Override protected void onDraw(Canvas c){
        bounds.set(0,0,getWidth(),getHeight());
        if(clip==null){if(poster!=null)c.drawBitmap(poster,null,bounds,paint);return;}
        Timeline cut=s.timeline;
        // The filmstrip still allows deliberate scrubbing outside a trim to extend it.
        boolean kept=cut!=null&&s.position>=cut.start&&s.position<=cut.end;
        double pos=kept?FrameTimes.inCut(clip.pts,cut,s.position,clip.ms)
                       :FrameTimes.position(clip.pts,s.position);
        if(pos<0){c.drawColor(Color.BLACK);return;}
        int i=(int)pos;
        double frac=pos-i;
        if(!s.neural.isChecked()||s.raw||!s.playing||frac<.06||frac>.94){
            c.drawBitmap(at((int)Math.round(pos)),null,bounds,paint);
        }else{
            c.drawBitmap(at(i),null,bounds,paint);
            Bitmap next=at(i+1);
            paint.setAlpha((int)(frac*255));
            c.drawBitmap(next,null,bounds,paint);
            paint.setAlpha(255);
        }
    }
}
