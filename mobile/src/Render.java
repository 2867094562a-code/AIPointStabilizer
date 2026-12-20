package studio.aipoint.mobile;

import android.content.Context;
import android.graphics.*;
import android.media.*;
import android.net.Uri;
import java.io.*;
import java.nio.ByteBuffer;

/** Short clip export using the platform encoder. Audio is copied when it is AAC. */
final class Render {
    interface Progress {void show(int percent);}
    static Matrix transform(double[] p,int w,int h){
        Matrix m=new Matrix();
        m.setScale((float)p[3],(float)p[3],w/2f,h/2f);
        m.postRotate((float)Math.toDegrees(p[2]),w/2f,h/2f);
        m.postTranslate((float)p[0]*w,(float)p[1]*h);
        return m;
    }
    private static byte clip(int v){return (byte)Math.min(255,Math.max(0,v));}
    static void fill(Bitmap b,Image im,int[] rgb){
        int w=b.getWidth(),h=b.getHeight();
        b.getPixels(rgb,0,w,0,0,w,h);
        Image.Plane[] planes=im.getPlanes();
        ByteBuffer y=planes[0].getBuffer(),u=planes[1].getBuffer(),v=planes[2].getBuffer();
        int ys=planes[0].getRowStride(),us=planes[1].getRowStride(),vs=planes[2].getRowStride();
        int yp=planes[0].getPixelStride(),up=planes[1].getPixelStride(),vp=planes[2].getPixelStride();
        for(int j=0;j<h;j++)for(int i=0;i<w;i++){
            int color=rgb[j*w+i],r=color>>16&255,g=color>>8&255,bv=color&255;
            y.put(j*ys+i*yp,clip(((66*r+129*g+25*bv+128)>>8)+16));
            if((i&1)==0&&(j&1)==0){
                u.put(j/2*us+i/2*up,clip(((-38*r-74*g+112*bv+128)>>8)+128));
                v.put(j/2*vs+i/2*vp,clip(((112*r-94*g-18*bv+128)>>8)+128));
            }
        }
    }

    static boolean export(Context c,Uri src,File file,int width,int height,int duration,Motion motion,
                          double[][] data,Progress progress) throws Exception {
        int w=width>=height?960:544,h=height>=width?960:544;
        if(width>=height)h=Math.max(64,Math.round(60f*height/width)*16);
        else w=Math.max(64,Math.round(60f*width/height)*16);
        MediaCodec encoder=null;
        MediaMuxer mux=null;
        MediaMetadataRetriever reader=new MediaMetadataRetriever();
        MediaExtractor audio=new MediaExtractor();
        try{
            reader.setDataSource(c,src);
            audio.setDataSource(c,src,null);
            mux=new MediaMuxer(file.getPath(),MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4);
            int aid=-1;
            for(int i=0;i<audio.getTrackCount();i++){
                MediaFormat af=audio.getTrackFormat(i);
                if("audio/mp4a-latm".equals(af.getString(MediaFormat.KEY_MIME))){
                    aid=mux.addTrack(af);audio.selectTrack(i);break;
                }
            }
            final int rate=24;
            int count=Math.max(1,Math.round(duration*rate/1000f));
            MediaFormat fmt=MediaFormat.createVideoFormat("video/avc",w,h);
            fmt.setInteger(MediaFormat.KEY_FRAME_RATE,rate);
            fmt.setInteger(MediaFormat.KEY_I_FRAME_INTERVAL,1);
            fmt.setInteger(MediaFormat.KEY_COLOR_FORMAT,MediaCodecInfo.CodecCapabilities.COLOR_FormatYUV420Flexible);
            fmt.setInteger(MediaFormat.KEY_BIT_RATE,4000000);
            encoder=MediaCodec.createEncoderByType("video/avc");
            encoder.configure(fmt,null,null,MediaCodec.CONFIGURE_FLAG_ENCODE);encoder.start();
            Bitmap target=Bitmap.createBitmap(w,h,Bitmap.Config.ARGB_8888);
            Canvas canvas=new Canvas(target);Paint paint=new Paint(Paint.FILTER_BITMAP_FLAG);
            int[] rgb=new int[w*h];Rect rect=new Rect(0,0,w,h);
            int i=0,vid=-1,idle=0;
            MediaCodec.BufferInfo info=new MediaCodec.BufferInfo();
            try(Frames frames=new Frames(c,src,reader)){
            while(true){
                if(Thread.currentThread().isInterrupted())throw new InterruptedException();
                if(i<=count){
                    int in=encoder.dequeueInputBuffer(5000);
                    if(in>=0){
                        long t=i*1000000L/rate;
                        if(i==count)encoder.queueInputBuffer(in,0,0,t,MediaCodec.BUFFER_FLAG_END_OF_STREAM);
                        else{
                            Bitmap f=frames.get(t,w,h);
                            if(f==null) throw new IOException("解码失败");
                            canvas.drawColor(Color.BLACK);canvas.save();
                            canvas.concat(transform(motion.sample(data,t/(duration*1000.)),w,h));
                            canvas.drawBitmap(f,null,rect,paint);canvas.restore();
                            Image input=encoder.getInputImage(in);
                            if(input==null)throw new IOException("编码器不支持 YUV 输入");
                            fill(target,input,rgb);
                            encoder.queueInputBuffer(in,0,w*h*3/2,t,0);
                            if(i%3==0)progress.show(i*100/count);
                        }
                        i++;idle=0;
                    }
                }
                int out=encoder.dequeueOutputBuffer(info,5000);
                if(out==MediaCodec.INFO_OUTPUT_FORMAT_CHANGED){
                    vid=mux.addTrack(encoder.getOutputFormat());mux.start();
                }else if(out>=0){
                    if(info.size>0 && (info.flags&MediaCodec.BUFFER_FLAG_CODEC_CONFIG)==0)
                        mux.writeSampleData(vid,encoder.getOutputBuffer(out),info);
                    encoder.releaseOutputBuffer(out,false);idle=0;
                    if((info.flags&MediaCodec.BUFFER_FLAG_END_OF_STREAM)!=0)break;
                }else if(++idle>1200)throw new IOException("编码超时");
            }
            }
            boolean sound=false;
            if(aid>=0){
                ByteBuffer buf=ByteBuffer.allocate(256*1024);
                while(audio.getSampleTrackIndex()>=0 && audio.getSampleTime()<duration*1000L){
                    if(audio.getSampleTime()<0){audio.advance();continue;}
                    buf.clear();int n=audio.readSampleData(buf,0);if(n<=0)break;
                    info.set(0,n,audio.getSampleTime(),MediaCodec.BUFFER_FLAG_KEY_FRAME);mux.writeSampleData(aid,buf,info);audio.advance();sound=true;
                }
            }
            mux.stop();return sound;
        }finally{
            if(encoder!=null)encoder.release();
            if(mux!=null)mux.release();
            audio.release();reader.release();
        }
    }
}
