package studio.aipoint.mobile;

import android.content.Context;
import android.graphics.*;
import android.media.*;
import android.net.Uri;
import java.io.*;

final class Render {
    interface Progress {void show(int percent,int mixed);}
    static Matrix transform(double[] p,int w,int h){
        Matrix m=new Matrix();
        m.setScale((float)p[3],(float)p[3],w/2f,h/2f);
        m.postRotate((float)Math.toDegrees(p[2]),w/2f,h/2f);
        m.postTranslate((float)p[0]*w,(float)p[1]*h);
        return m;
    }
    static Matrix preview(double[] p,int w,int h){
        double[] t=p.clone();
        // TextureView uses an affine transform during playback. Keep edges in view.
        double aspect=Math.max((double)w/h,(double)h/w);
        double free=Math.max(0,(t[3]-1-Math.abs(t[2])*aspect)*.5/(1+aspect*Math.abs(t[2])));
        t[0]=Motion.limit(t[0],free);t[1]=Motion.limit(t[1],free);
        return transform(t,w,h);
    }
    static class Pair implements AutoCloseable {
        final Bitmap[] images=new Bitmap[2];
        final int[] ids={-1,-1};
        final Paint paint=new Paint(Paint.FILTER_BITMAP_FLAG);
        final Rect rect;
        final Frames reader;
        final double fps;
        final int total;
        final Motion motion;
        final double[][] transforms;
        Pair(Frames r,int w,int h,double fps,int n,Motion m,double[][] data){
            reader=r;rect=new Rect(0,0,w,h);this.fps=fps;total=n;motion=m;transforms=data;
            for(int k=0;k<2;k++)images[k]=Bitmap.createBitmap(w,h,Bitmap.Config.ARGB_8888);
        }
        Bitmap at(int index)throws Exception{
            int pos=index%2;
            if(ids[pos]==index)return images[pos];
            int w=rect.width(),h=rect.height();
            Bitmap raw=reader.get(Math.round(index*1e6/fps),w,h);
            if(raw==null)throw new IOException("无法解码视频");
            Matrix affine=transform(motion.sample(transforms,index/(double)total),w,h);
            Matrix inv=new Matrix();float[] values=new float[9];
            affine.invert(inv);inv.getValues(values);
            if(!Core.edge(raw,images[pos],values)){
                Canvas canvas=new Canvas(images[pos]);canvas.drawColor(Color.BLACK);
                canvas.concat(affine);canvas.drawBitmap(raw,null,rect,paint);
            }
            ids[pos]=index;
            return images[pos];
        }
        public void close(){for(Bitmap img:images)img.recycle();}
    }

    static int export(Context c,Uri src,File file,int width,int height,int duration,Motion motion,
          double[][] data,Timeline timeline,Music music,boolean neural,Progress progress)throws Exception {
        int w,h;
        double factor=Math.min(1920./Math.max(width,height),1080./Math.min(width,height));
        w=Math.max(64,(int)Math.round(factor*width/2)*2);h=Math.max(64,(int)Math.round(factor*height/2)*2);
        if(Math.abs((double)width/height-16./9)<.03){w=1920;h=1080;}
        else if(Math.abs((double)height/width-16./9)<.03){w=1080;h=1920;}
        int count=timeline.count();
        Music.Track track=music==null?null:music.encode(timeline);
        MediaCodec enc=null;
        MediaMuxer mux=null;
        MediaMetadataRetriever reader=new MediaMetadataRetriever();
        try{
            reader.setDataSource(c,src);
            int total=0;
            try{total=Integer.parseInt(reader.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_FRAME_COUNT));}
            catch(Exception ignored){}
            if(total<=0){
                MediaExtractor extractor=new MediaExtractor();
                try{
                    extractor.setDataSource(c,src,null);
                    for(int k=0;k<extractor.getTrackCount();k++){
                        MediaFormat f=extractor.getTrackFormat(k);
                        if(f.getString(MediaFormat.KEY_MIME).startsWith("video/")){
                            extractor.selectTrack(k);
                            while(extractor.getSampleTrackIndex()>=0){total++;extractor.advance();}
                            break;
                        }
                    }
                }finally{extractor.release();}
            }
            if(total<=0)throw new IOException("缺少视频帧");
            double fps=total*1000./duration;
            mux=new MediaMuxer(file.getPath(),MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4);
            int aid=track!=null?mux.addTrack(track.format):-1;
            MediaFormat fmt=MediaFormat.createVideoFormat("video/avc",w,h);
            fmt.setInteger(MediaFormat.KEY_FRAME_RATE,60);
            fmt.setInteger(MediaFormat.KEY_I_FRAME_INTERVAL,2);
            fmt.setInteger(MediaFormat.KEY_COLOR_FORMAT,MediaCodecInfo.CodecCapabilities.COLOR_FormatYUV420Flexible);
            fmt.setInteger(MediaFormat.KEY_BIT_RATE,14000000);
            enc=MediaCodec.createEncoderByType("video/avc");
            enc.configure(fmt,null,null,MediaCodec.CONFIGURE_FLAG_ENCODE);enc.start();
            int i=0,vid=-1,idle=0;
            MediaCodec.BufferInfo info=new MediaCodec.BufferInfo();
            try(Frames frames=new Frames(c,src,reader);Core flow=new Core(c,neural);
                Pair pair=new Pair(frames,w,h,fps,total,motion,data)){
                while(true){
                    if(Thread.currentThread().isInterrupted())throw new InterruptedException();
                    if(i<=count){
                        int in=enc.dequeueInputBuffer(5000);
                        if(in>=0){
                            long t=i*1000000L/60;
                            if(i==count)enc.queueInputBuffer(in,0,0,t,MediaCodec.BUFFER_FLAG_END_OF_STREAM);
                            else{
                                double pos=Math.min(total-1,timeline.source(i/60.)*fps);
                                int a=(int)pos,b=Math.min(a+1,total-1);
                                Bitmap before=pair.at(a),after=a==b?pair.images[1-a%2]:pair.at(b);
                                flow.write(enc.getInputImage(in),before,after,(float)(pos-a));
                                enc.queueInputBuffer(in,0,w*h*3/2,t,0);
                                if(i%4==0)progress.show(i*100/count,flow.mixed);
                            }
                            i++;idle=0;
                        }
                    }
                    int out=enc.dequeueOutputBuffer(info,5000);
                    if(out==MediaCodec.INFO_OUTPUT_FORMAT_CHANGED){
                        vid=mux.addTrack(enc.getOutputFormat());mux.start();
                    }else if(out>=0){
                        if(info.size>0&&(info.flags&MediaCodec.BUFFER_FLAG_CODEC_CONFIG)==0)
                            mux.writeSampleData(vid,enc.getOutputBuffer(out),info);
                        enc.releaseOutputBuffer(out,false);idle=0;
                        if((info.flags&MediaCodec.BUFFER_FLAG_END_OF_STREAM)!=0)break;
                    }else if(++idle>1200)throw new IOException("视频编码超时");
                }
                if(track!=null)track.mux(mux,aid,count);
                mux.stop();return flow.mixed;
            }
        }finally{
            if(enc!=null)enc.release();
            if(mux!=null)mux.release();
            reader.release();
        }
    }
}
