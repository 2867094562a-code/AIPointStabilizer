package studio.aipoint.mobile;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Rect;
import android.media.*;
import android.net.Uri;
import java.nio.ByteBuffer;
import java.io.IOException;

/** Sequential short-clip reader. No persistent cache. Fall back on devices without YUV planes. */
final class Frames implements AutoCloseable {
    final MediaMetadataRetriever fallback;
    private MediaExtractor source;
    private MediaCodec codec;
    private Bitmap last;
    private long at=Long.MIN_VALUE;
    private boolean finished,eof;
    private int interval=16000, rotation;
    private int[] pixels;
    Frames(Context context,Uri uri,MediaMetadataRetriever reader){
        fallback=reader;
        try{
            source=new MediaExtractor();
            source.setDataSource(context,uri,null);
            for(int i=0;i<source.getTrackCount();i++){
                MediaFormat f=source.getTrackFormat(i);
                String mime=f.getString(MediaFormat.KEY_MIME);
                if(!mime.startsWith("video/"))continue;
                if(f.containsKey(MediaFormat.KEY_ROTATION)){
                    rotation=(360+f.getInteger(MediaFormat.KEY_ROTATION))%360;
                    f.setInteger(MediaFormat.KEY_ROTATION,0);
                }
                int fps=0;
                if(f.containsKey(MediaFormat.KEY_FRAME_RATE))fps=f.getNumber(MediaFormat.KEY_FRAME_RATE).intValue();
                if(fps>0)interval=500000/fps;
                source.selectTrack(i);
                codec=MediaCodec.createDecoderByType(mime);
                f.setInteger(MediaFormat.KEY_COLOR_FORMAT,MediaCodecInfo.CodecCapabilities.COLOR_FormatYUV420Flexible);
                codec.configure(f,null,null,0);codec.start();break;
            }
        }catch(Exception e){close();}
    }

    Bitmap get(long us,int width,int height){
        if(codec!=null){
            try{
                if(at<us-interval&&!finished)readUntil(us-interval,width,height);
                if(last!=null)return last;
            }catch(Exception ignored){close();}
        }
        if(last!=null)last.recycle();
        last=fallback.getScaledFrameAtTime(us,MediaMetadataRetriever.OPTION_CLOSEST,width,height);
        return last;
    }
    private void readUntil(long min,int width,int height) throws Exception{
        MediaCodec.BufferInfo info=new MediaCodec.BufferInfo();
        int stalls=0;
        while(!finished&&at<min){
            if(!eof){
                int in=codec.dequeueInputBuffer(2000);
                if(in>=0){
                    ByteBuffer buf=codec.getInputBuffer(in);
                    int n=source.readSampleData(buf,0);
                    if(n<0){
                        codec.queueInputBuffer(in,0,0,0,MediaCodec.BUFFER_FLAG_END_OF_STREAM);eof=true;
                    }else{
                        codec.queueInputBuffer(in,0,n,source.getSampleTime(),0);
                        source.advance();
                    }
                }
            }
            int id=codec.dequeueOutputBuffer(info,5000);
            if(id<0){
                if(++stalls>400)throw new IOException("解码超时");
                continue;
            }
            stalls=0;
            try{
                finished=(info.flags&MediaCodec.BUFFER_FLAG_END_OF_STREAM)!=0;
                if(info.size>0){
                    at=info.presentationTimeUs;
                    if(at>=min || finished){
                        Image im=codec.getOutputImage(id);
                        if(im==null)throw new IOException("不支持 YUV");
                        convert(im,width,height);
                    }
                }
            }finally{codec.releaseOutputBuffer(id,false);}
        }
    }
    private static int clamp(int n){return n<0?0:Math.min(n,255);}
    private void convert(Image im,int maxW,int maxH) throws IOException{
        Rect box=im.getCropRect();
        boolean swap=rotation==90||rotation==270;
        int rw=swap?box.height():box.width(),rh=swap?box.width():box.height();
        double ratio=Math.min((double)maxW/rw,(double)maxH/rh);
        int w=(int)Math.round(rw*ratio),h=(int)Math.round(rh*ratio);
        if(last==null){
            last=Bitmap.createBitmap(w,h,Bitmap.Config.ARGB_8888);
            pixels=new int[w*h];
        }
        Image.Plane[] planes=im.getPlanes();
        if(planes.length!=3)throw new IOException("不支持的颜色格式");
        ByteBuffer y=planes[0].getBuffer(),u=planes[1].getBuffer(),v=planes[2].getBuffer();
        int ys=planes[0].getRowStride(),us=planes[1].getRowStride(),vs=planes[2].getRowStride();
        int yp=planes[0].getPixelStride(),up=planes[1].getPixelStride(),vp=planes[2].getPixelStride();
        for(int j=0;j<h;j++){
            int sy=(2*j+1)*rh/(2*h);
            for(int i=0;i<w;i++){
                int sx=(2*i+1)*rw/(2*w);
                int a=swap?sy:sx,b=swap?sx:sy;
                if(rotation==270||rotation==180)a=box.width()-1-a;
                if(rotation==90||rotation==180)b=box.height()-1-b;
                a+=box.left;b+=box.top;
                int l=298*((y.get(b*ys+a*yp)&255)-16)+128;
                int cb=(u.get(b/2*us+(a/2)*up)&255)-128;
                int cr=(v.get(b/2*vs+(a/2)*vp)&255)-128;
                int r=clamp((l+409*cr)>>8),g=clamp((l-100*cb-208*cr)>>8),bl=clamp((l+516*cb)>>8);
                pixels[j*w+i]=0xff000000|r<<16|g<<8|bl;
            }
        }
        last.setPixels(pixels,0,w,0,0,w,h);
    }
    public void close(){
        if(codec!=null){codec.release();codec=null;}
        if(source!=null){source.release();source=null;}
        if(last!=null){last.recycle();last=null;}
    }
}
