package studio.aipoint.mobile;

import android.content.Context;
import android.media.*;
import android.net.Uri;
import java.io.*;
import java.nio.*;
import java.util.*;

final class Music {
    static final int RATE=44100;
    short[] pcm;
    double[] hits;
    double offset;
    String name;
    boolean original;
    Music(String title,short[] mono,boolean src){
        name=title;pcm=mono;original=src;hits=detect(mono);
    }
    private Music(){}
    Music snapshot(){
        Music copy=new Music();
        copy.name=name;copy.pcm=pcm;copy.hits=hits;copy.original=original;copy.offset=offset;
        return copy;
    }
    static Music groove(){
        short[] a=new short[32*RATE];
        Random noise=new Random(109);
        double[] tones={220,329.628,440,293.66,196,329.628,392,261.626};
        for(int i=0;i<a.length;i++){
            double s=(double)i/RATE,t=s%.5,hat=s%.25;
            int j=(int)(s*2);
            double bass= Math.sin(6.283185*(54*t+2.7*(1-Math.exp(-38*t))))*Math.exp(-17*t);
            double lead= Math.sin(6.283185*tones[j%8]*t)*Math.exp(-5*t)*Math.min(1,t*90);
            double percussion=(noise.nextDouble()*2-1)*(.13*Math.exp(-75*hat)+(j%2)*.20*Math.exp(-28*t));
            a[i]=(short)(30000*(.57*bass+.22*lead+percussion));
        }
        Music m=new Music("律动 120 BPM",a,false);
        m.hits=new double[64];for(int i=0;i<64;i++)m.hits[i]=i*.5;return m;
    }
    static double[] detect(short[] a){
        int size=441,n=a.length/size;
        double prev=0;double[] diff=new double[n];ArrayList<Double> beats=new ArrayList<>();
        for(int i=0;i<n;i++){
            double s=0;
            for(int j=0;j<size;j++){int k=i*size+j;s+=Math.abs(a[k])+.7*Math.abs(a[k]-a[Math.max(0,k-1)]);}
            diff[i]=Math.max(0,s-prev);prev=prev*.6+s*.4;
        }
        int last=-30;
        for(int i=1;i<n-1;i++){
            double sum=0;int count=0;
            for(int j=Math.max(0,i-18);j<Math.min(n,i+19);j++){sum+=diff[j];count++;}
            if(diff[i]<Math.max(22000,sum/count*2.2)||diff[i]<diff[i-1]||diff[i]<diff[i+1])continue;
            if(i-last>20){beats.add(i*.01);last=i;}
            else if(diff[i]>diff[last]){beats.set(beats.size()-1,i*.01);last=i;}
        }
        double[] t=new double[beats.size()];for(int i=0;i<t.length;i++)t[i]=beats.get(i);
        return t;
    }
    double align(Timeline t){
        if(original||hits.length==0)return Double.NaN;
        double high=t.output(t.hero),best=Double.POSITIVE_INFINITY;
        for(double b:hits)if(Math.abs(b-high)<Math.abs(best-high))best=b;
        offset=best-high;
        return best;
    }
    short[] render(Timeline t){
        int n=(int)Math.round(t.count()*RATE/60.);
        short[] result=new short[n];
        double delta=offset;
        int first=(int)Math.ceil(t.start*RATE-1e-7);
        int last=Math.min(pcm.length,(int)Math.ceil(t.end*RATE-1e-7))-1;
        for(int i=0;i<n;i++){
            double time=(double)i/RATE;
            double pos=(original?t.source(time):time+delta)*RATE;
            if(pos<0||pos>=pcm.length||original&&(pos>=t.end*RATE||last<first))continue;
            if(original)pos=Math.max(first,Math.min(last,pos));
            int j=(int)pos,next=Math.min(j+1,original?last:pcm.length-1);
            double fade=Math.min(1,Math.min(i,n-1-i)/310.);
            result[i]=(short)(fade*(pcm[j]+(pcm[next]-pcm[j])*(pos-j)));
        }
        return result;
    }

    // Decode at most 32 seconds. Longer than the slowest 15-second clip.
    static Music read(Context c,Uri uri,boolean source)throws Exception{
        MediaExtractor ex=new MediaExtractor();MediaCodec dec=null;
        try{
            ex.setDataSource(c,uri,null);
            MediaFormat fmt=null;
            for(int i=0;i<ex.getTrackCount();i++){
                MediaFormat f=ex.getTrackFormat(i);
                if(f.getString(MediaFormat.KEY_MIME).startsWith("audio/")){
                    fmt=f;ex.selectTrack(i);break;
                }
            }
            if(fmt==null)throw new IOException("未找到音轨");
            dec=MediaCodec.createDecoderByType(fmt.getString(MediaFormat.KEY_MIME));
            dec.configure(fmt,null,null,0);dec.start();
            short[] output=new short[32*RATE];int n=0;double pos=0;
            MediaCodec.BufferInfo info=new MediaCodec.BufferInfo();boolean eof=false;
            int channels=fmt.getInteger(MediaFormat.KEY_CHANNEL_COUNT),rate=fmt.getInteger(MediaFormat.KEY_SAMPLE_RATE),idle=0;
            while(n<output.length&&!Thread.currentThread().isInterrupted()){
                if(!eof){
                    int k=dec.dequeueInputBuffer(3000);
                    if(k>=0){
                        int len=ex.readSampleData(dec.getInputBuffer(k),0);
                        if(len<0){eof=true;dec.queueInputBuffer(k,0,0,0,MediaCodec.BUFFER_FLAG_END_OF_STREAM);}
                        else{dec.queueInputBuffer(k,0,len,ex.getSampleTime(),0);ex.advance();}
                    }
                }
                int id=dec.dequeueOutputBuffer(info,3000);
                if(id==MediaCodec.INFO_OUTPUT_FORMAT_CHANGED){
                    MediaFormat f=dec.getOutputFormat();
                    channels=f.getInteger(MediaFormat.KEY_CHANNEL_COUNT);rate=f.getInteger(MediaFormat.KEY_SAMPLE_RATE);
                    if(f.containsKey(MediaFormat.KEY_PCM_ENCODING)&&f.getInteger(MediaFormat.KEY_PCM_ENCODING)!=AudioFormat.ENCODING_PCM_16BIT)throw new IOException("需要 PCM 16 位音频");
                }
                if(id<0){if(++idle>500)throw new IOException("音频解码超时");continue;}
                idle=0;
                ByteBuffer raw=dec.getOutputBuffer(id);
                if(info.size>0&&raw!=null){
                    raw.order(ByteOrder.LITTLE_ENDIAN);raw.position(info.offset);raw.limit(info.offset+info.size);
                    while(raw.remaining()>=channels*2 && n<output.length){
                        int mix=0;for(int j=0;j<channels;j++)mix+=raw.getShort();
                        pos+=RATE/(double)rate;
                        while(pos>=1 && n<output.length){output[n++]=(short)(mix/channels);pos--;}
                    }
                }
                dec.releaseOutputBuffer(id,false);
                if((info.flags&MediaCodec.BUFFER_FLAG_END_OF_STREAM)!=0)break;
            }
            if(n<100)throw new IOException("空音频");
            return new Music(source?"原声":"本地配乐",Arrays.copyOf(output,n),source);
        }finally{ex.release();if(dec!=null)dec.release();}
    }

    static final class Track {
        MediaFormat format;
        final ArrayList<byte[]> packets=new ArrayList<>();
        void mux(MediaMuxer mux,int track,int frames){
            MediaCodec.BufferInfo info=new MediaCodec.BufferInfo();
            for(int k=0;k<packets.size();k++){
                long t=k*1024000000L/RATE;
                if(t>=frames*1000000L/60)break;
                byte[] packet=packets.get(k);
                info.set(0,packet.length,t,MediaCodec.BUFFER_FLAG_KEY_FRAME);
                mux.writeSampleData(track,ByteBuffer.wrap(packet),info);
            }
        }
    }
    Track encode(Timeline t)throws Exception{
        short[] samples=render(t);
        MediaCodec enc=MediaCodec.createEncoderByType("audio/mp4a-latm");
        try{
            // Android C2 AAC-LC introduces two 1024-sample priming packets and
            // may drop a partial input block at EOS. Drain with zero padding.
            boolean c2="c2.android.aac.encoder".equals(enc.getCanonicalName());
            int needed=(samples.length+1023)/1024;
            short[] a=Arrays.copyOf(samples,(needed+3)*1024);
            MediaFormat fmt=MediaFormat.createAudioFormat("audio/mp4a-latm",RATE,1);
            fmt.setInteger(MediaFormat.KEY_BIT_RATE,128000);
            fmt.setInteger(MediaFormat.KEY_AAC_PROFILE,MediaCodecInfo.CodecProfileLevel.AACObjectLC);
            enc.configure(fmt,null,null,MediaCodec.CONFIGURE_FLAG_ENCODE);enc.start();
            Track track=new Track();int pos=0,idle=0;boolean done=false;
            MediaCodec.BufferInfo info=new MediaCodec.BufferInfo();
            while(true){
                if(!done){
                    int i=enc.dequeueInputBuffer(5000);
                    if(i>=0){
                        ByteBuffer b=enc.getInputBuffer(i);b.clear();b.order(ByteOrder.LITTLE_ENDIAN);
                        int n=Math.min(a.length-pos,Math.min(2048,b.capacity()/2));
                        b.asShortBuffer().put(a,pos,n);done=n==0;
                        enc.queueInputBuffer(i,0,n*2,pos*1000000L/RATE,done?MediaCodec.BUFFER_FLAG_END_OF_STREAM:0);pos+=n;
                    }
                }
                int id=enc.dequeueOutputBuffer(info,5000);
                if(id==MediaCodec.INFO_OUTPUT_FORMAT_CHANGED)track.format=enc.getOutputFormat();
                if(id<0){if(++idle>500)throw new IOException("音频编码超时");continue;}
                idle=0;
                if(info.size>0&&(info.flags&MediaCodec.BUFFER_FLAG_CODEC_CONFIG)==0){
                    byte[] packet=new byte[info.size];ByteBuffer b=enc.getOutputBuffer(id);b.position(info.offset);b.get(packet);
                    track.packets.add(packet);
                }
                enc.releaseOutputBuffer(id,false);
                if((info.flags&MediaCodec.BUFFER_FLAG_END_OF_STREAM)!=0)break;
            }
            if(track.packets.isEmpty()||track.format==null)throw new IOException("编码器没有返回音频");
            int delay=track.format.getInteger(MediaFormat.KEY_ENCODER_DELAY,c2?2048:1024);
            int skip=delay>0?(delay+512)/1024:(c2?2:1);
            if(track.packets.size()<needed+skip)throw new IOException("音频编码不完整");
            track.packets.subList(0,skip).clear();
            track.packets.subList(needed,track.packets.size()).clear();
            return track;
        }finally{enc.release();}
    }
}
