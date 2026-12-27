package studio.aipoint.mobile;

import android.content.Context;
import android.media.MediaExtractor;
import android.media.MediaFormat;
import android.net.Uri;
import java.io.IOException;
import java.util.Arrays;

/** Presentation order, including VFR, non-zero start offsets and reordered B frames. */
final class FrameTimes {
    static long[] read(Context context, Uri uri) throws IOException {
        MediaExtractor ex=new MediaExtractor();
        try {
            ex.setDataSource(context,uri,null);
            for(int i=0;i<ex.getTrackCount();i++){
                if(!ex.getTrackFormat(i).getString(MediaFormat.KEY_MIME).startsWith("video/"))continue;
                ex.selectTrack(i);
                long[] pts=new long[8192];
                int n=0;
                while(ex.getSampleTrackIndex()>=0){
                    if(n==pts.length)throw new IOException("视频帧数过多");
                    pts[n++]=ex.getSampleTime();
                    if(!ex.advance())break;
                }
                Arrays.sort(pts,0,n);
                int j=0;
                for(int k=0;k<n;k++)if(j==0||pts[j-1]!=pts[k])pts[j++]=pts[k];
                if(j>0)return Arrays.copyOf(pts,j);
            }
            throw new IOException("没有可用的视频帧");
        } finally {ex.release();}
    }
    // Some containers outlast the video by 2-4 frames (AAC tail). Ease out
    // the discrepancy over the last second, leaving intentional long holds alone.
    static double videoTime(long[] pts,double seconds,int ms){
        double last=pts[pts.length-1]*1e-6;
        double end=ms*.001-1./60;
        double extra=end-last;
        // Android reports duration in whole milliseconds. A normal 60 Hz
        // clip can look a fraction of a millisecond longer. Slowing the tail
        // for that rounding error would synthesize frames at normal speed.
        if(extra<=.001001||extra>.1||end<.2)return seconds;
        int n=pts.length;
        if(n>1){
            long step=pts[n-1]-pts[n-2];
            // The last native frame of e.g. a 24 Hz clip lasts longer than
            // one output tick. A complete native frame is not an audio tail.
            if(Math.abs(ms*1000L-pts[n-1]-step)<=1002)return seconds;
        }
        double u=Math.max(0,Math.min(1,1+(seconds-end)/Math.min(1,end)));
        return seconds-extra*u*u*(3-2*u);
    }
    // Use presentation timestamps, including for variable-rate or subsampled previews.
    static int lowerBound(long[] pts,double seconds){
        int i=Arrays.binarySearch(pts,Math.round(seconds*1e6));
        return i<0?-i-1:i;
    }
    static double inCut(long[] pts,Timeline t,double seconds,int ms){
        int first=lowerBound(pts,t.start),last=lowerBound(pts,t.end)-1;
        if(first>last)return -1;
        double at=position(pts,videoTime(pts,seconds,ms));
        return Math.max(first,Math.min(last,at));
    }
    static double exportPosition(double pos,boolean neural){
        // Match the native flow kernel's cutoffs before touching the decoder.
        int i=(int)pos;
        float t=(float)(pos-i);
        if(!neural)return t<.5f?i:i+1;
        if(t<=.015f)return i;
        if(t>=.985f)return i+1;
        return pos;
    }
    static double position(long[] pts,double seconds){
        long us=Math.round(seconds*1e6);
        if(us<=pts[0])return 0;
        if(us>=pts[pts.length-1])return pts.length-1;
        int i=Arrays.binarySearch(pts,us);
        if(i>=0)return i;
        i=-i-2;
        long gap=pts[i+1]-pts[i];
        if(gap>200000)return i;
        return i+(us-pts[i])/(double)gap;
    }
}
