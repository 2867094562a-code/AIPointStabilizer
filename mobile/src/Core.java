package studio.aipoint.mobile;

import android.content.Context;
import android.graphics.Bitmap;
import android.media.Image;
import java.io.*;
import java.nio.ByteBuffer;
import java.security.MessageDigest;

final class Core implements AutoCloseable {
    static { System.loadLibrary("apflow"); }
    long handle;
    int mixed;
    static native boolean decode(ByteBuffer[] planes,int[] layout,int left,int top,int w,int h,int rotation,Bitmap target);
    static native boolean edge(Bitmap from,Bitmap to,float[] matrix);
    static native int output(long h,Bitmap a,Bitmap b,float t,ByteBuffer[] planes,int[] layout);
    private static native long load(String path);
    private static native void free(long ptr);

    static ByteBuffer[] buffers(Image img){
        Image.Plane[] p=img.getPlanes();
        return new ByteBuffer[]{p[0].getBuffer().slice(),p[1].getBuffer().slice(),p[2].getBuffer().slice()};
    }
    static int[] layout(Image img){
        Image.Plane[] p=img.getPlanes();
        return new int[]{p[0].getRowStride(),p[0].getPixelStride(),p[1].getRowStride(),p[1].getPixelStride(),p[2].getRowStride(),p[2].getPixelStride()};
    }
    private static void model(Context context,File dir,String name,String hash)throws Exception{
        File path=new File(dir,name);
        if(!path.exists()){
            File tmp=File.createTempFile("install",".tmp",dir);
            try{
                try(InputStream in=context.getAssets().open(name);OutputStream out=new FileOutputStream(tmp)){
                    byte[] buf=new byte[32768];
                    for(int k;(k=in.read(buf))>=0;)out.write(buf,0,k);
                }
                if(!tmp.renameTo(path))throw new IOException("权重安装失败");
            }finally{tmp.delete();}
        }
        MessageDigest md=MessageDigest.getInstance("SHA-256");
        try(InputStream in=new FileInputStream(path)){
            byte[] buf=new byte[32768];
            for(int k;(k=in.read(buf))>=0;)md.update(buf,0,k);
        }
        StringBuilder hex=new StringBuilder();
        for(byte b:md.digest())hex.append(String.format("%02x",b&255));
        if(!hex.toString().equals(hash)){path.delete();throw new IOException("模型校验未通过，请重试");}
    }
    private final Context context;
    Core(Context context){this.context=context;}
    private void loadModel()throws Exception{
        File dir=context.getDir("rife46",Context.MODE_PRIVATE);
        model(context,dir,"flownet.param","724569596bcd1e7b9fa50455c604777ebed99746d2ef40aa86e31b5725f1053c");
        model(context,dir,"flownet.bin","f334ed2260149ce0188a6dcf049844e8b0cdd912e01cbcfb63553157d2508958");
        handle=load(dir.getAbsolutePath());
        if(handle==0)throw new IOException("RIFE 模型加载失败");
    }
    void write(Image img,Bitmap a,Bitmap b,float t)throws Exception{
        if(img==null)throw new IOException("设备不支持 YUV 编码");
        // Same-rate exports and nearest-frame sampling never need weights.
        if(handle==0&&t>0&&t<1)loadModel();
        int n=output(handle,a,b,t,buffers(img),layout(img));
        if(n<0)throw new IOException(n==-2?"RIFE 推理失败":"编码器平面不可用");
        mixed+=n;
    }
    public void close(){if(handle!=0)free(handle);handle=0;}
}
