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
        if(extra<=0||extra>.1||end<.2)return seconds;
        double u=Math.max(0,Math.min(1,1+(seconds-end)/Math.min(1,end)));
        return seconds-extra*u*u*(3-2*u);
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
