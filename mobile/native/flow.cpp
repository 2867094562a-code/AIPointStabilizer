// RIFE 4.6, full four-block motion estimation with full-size color reconstruction.
#include <jni.h>
#include <android/bitmap.h>
#include <net.h>
#include <layer.h>
#include <algorithm>
#include <cmath>
#include <stdint.h>
#include <memory>
#include <string>
using std::max;
using std::min;
using byte=uint8_t;
static inline int clamp(int x){return max(0,min(255,x));}
static inline float bound(float x,int n){return std::min(float(n-1),std::max(0.f,x));}
struct Grid {
    int x0,x1,y0,y1;float u,v;
    Grid(float x,float y,int w,int h) {
        x=bound(x,w);y=bound(y,h);x0=(int)x;y0=(int)y;x1=min(x0+1,w-1);y1=min(y0+1,h-1);
        u=x-x0;v=y-y0;
    }
    template<typename T> inline float get(const T* p,int row,int stride=1) const {
        const T *a=p+y0*row,*b=p+y1*row;
        float f=a[x0*stride]*(1-u)+a[x1*stride]*u;
        float g=b[x0*stride]*(1-u)+b[x1*stride]*u;
        return f+(g-f)*v;
    }
};

class Warp:public ncnn::Layer {
public:
    int forward(const std::vector<ncnn::Mat>& in,std::vector<ncnn::Mat>& out,const ncnn::Option& opt)const override {
        const ncnn::Mat& im=in[0];const ncnn::Mat& flow=in[1];
        int w=im.w,h=im.h;
        if(im.elemsize!=4||flow.c!=2||flow.w!=w||flow.h!=h)return -1;
        out[0].create(w,h,im.c,4u,opt.blob_allocator);
        if(out[0].empty())return -100;
        const float* dx=flow.channel(0);const float* dy=flow.channel(1);
        for(int c=0;c<im.c;c++){
            const float* a=im.channel(c);float* b=out[0].channel(c);
            for(int y=0;y<h;y++)for(int x=0;x<w;x++){
                int i=y*w+x;b[i]=Grid(x+dx[i],y+dy[i],w,h).get(a,w);
            }
        }
        return 0;
    }
};
DEFINE_LAYER_CREATOR(Warp)
struct Picture {
    JNIEnv* e;jobject b;AndroidBitmapInfo info{};byte* pixels=nullptr;
    Picture(JNIEnv* env,jobject bitmap):e(env),b(bitmap){
        if(AndroidBitmap_getInfo(e,b,&info)==0&&info.format==ANDROID_BITMAP_FORMAT_RGBA_8888)
            AndroidBitmap_lockPixels(e,b,(void**)&pixels);
    }
    ~Picture(){if(pixels)AndroidBitmap_unlockPixels(e,b);}
};
struct Yuv {
    byte* p[3];int stride[3],step[3];
    bool setup(JNIEnv *e,jobjectArray buffers,jintArray layout,int w,int h){
        jint vals[6];e->GetIntArrayRegion(layout,0,6,vals);
        for(int i=0;i<3;i++){
            jobject buf=e->GetObjectArrayElement(buffers,i);
            p[i]=(byte*)e->GetDirectBufferAddress(buf);
            stride[i]=vals[2*i];step[i]=vals[2*i+1];
            int x=(w-1)/(i?2:1),y=(h-1)/(i?2:1);
            if(!p[i]||!x||!y||step[i]<1||stride[i]<1||e->GetDirectBufferCapacity(buf)<=y*stride[i]+x*step[i])return false;
        }
        return true;
    }
};

extern "C" JNIEXPORT jboolean JNICALL Java_studio_aipoint_mobile_Core_decode(JNIEnv *e,jclass,jobjectArray buffers,jintArray layout,int left,int top,int sw,int sh,int rot,jobject bitmap){
    Picture im(e,bitmap);Yuv f;
    if(!im.pixels||!f.setup(e,buffers,layout,left+sw,top+sh))return false;
    int w=im.info.width,h=im.info.height;
    bool swap=rot==90||rot==270;
    int rw=swap?sh:sw,rh=swap?sw:sh;
    #pragma omp parallel for num_threads(3) if(w*h>200000)
    for(int j=0;j<h;j++){
        int y=(2*j+1)*rh/(2*h);
        byte* out=im.pixels+j*im.info.stride;
        for(int i=0;i<w;i++){
            int x=(2*i+1)*rw/(2*w),a=swap?y:x,b=swap?x:y;
            if(rot==270||rot==180)a=sw-1-a;
            if(rot==90||rot==180)b=sh-1-b;
            a+=left;b+=top;
            int l=298*(int(f.p[0][b*f.stride[0]+a*f.step[0]])-16)+128;
            int u=int(f.p[1][b/2*f.stride[1]+a/2*f.step[1]])-128;
            int v=int(f.p[2][b/2*f.stride[2]+a/2*f.step[2]])-128;
            *out++=clamp((l+409*v)>>8);*out++=clamp((l-100*u-208*v)>>8);
            *out++=clamp((l+516*u)>>8);*out++=255;
        }
    }
    return true;
}
extern "C" JNIEXPORT jlong JNICALL Java_studio_aipoint_mobile_Core_load(JNIEnv* e,jclass,jstring path){
    std::unique_ptr<ncnn::Net> net(new ncnn::Net);
    net->opt.num_threads=3;
    net->opt.use_fp16_storage=false;net->opt.use_fp16_arithmetic=false;
    net->opt.use_bf16_storage=false;
    net->register_custom_layer("rife.Warp",Warp_layer_creator);
    const char* name=e->GetStringUTFChars(path,nullptr);
    std::string base(name);e->ReleaseStringUTFChars(path,name);
    if(net->load_param((base+"/flownet.param").c_str())||net->load_model((base+"/flownet.bin").c_str()))return 0;
    return (jlong)net.release();
}
extern "C" JNIEXPORT void JNICALL Java_studio_aipoint_mobile_Core_free(JNIEnv*,jclass,jlong handle){
    delete (ncnn::Net*)handle;
}
static ncnn::Mat image(const Picture& p,int w,int h) {
    auto m=ncnn::Mat::from_pixels_resize(p.pixels,ncnn::Mat::PIXEL_RGBA2RGB,p.info.width,p.info.height,p.info.stride,w,h);
    const float norm[]={1/255.f,1/255.f,1/255.f};m.substract_mean_normalize(nullptr,norm);
    return m;
}
// 1 neural, 0 real input or cut, -1 conversion error, -2 inference error.
extern "C" JNIEXPORT jint JNICALL Java_studio_aipoint_mobile_Core_output(JNIEnv* e,jclass,jlong handle,jobject first,jobject second,jfloat t,jobjectArray buffers,jintArray layout){
    Picture a(e,first),b(e,second);
    int w=a.info.width,h=a.info.height;
    Yuv f;
    if(!a.pixels||!b.pixels||b.info.width!=a.info.width||b.info.height!=a.info.height||!f.setup(e,buffers,layout,w,h))return -1;
    bool mix=handle&&t>.015f&&t<.985f;
    int fw=w>h?192:128,fh=w>h?128:192;
    if(w==h)fw=fh=160;
    ncnn::Mat flow,mask;
    const float* ch[5]={};
    if(mix){
        ncnn::Net* net=(ncnn::Net*)handle;
        auto x=image(a,fw,fh),y=image(b,fw,fh);
        double diff=0;
        const float *l=x.channel(1),*r=y.channel(1);
        for(int i=0;i<fw*fh;i++)diff+=std::abs(l[i]-r[i]);
        if(diff>.19*fw*fh)mix=false;
        else{
            auto ex=net->create_extractor();
            ncnn::Mat step(fw,fh,1);step.fill(t);
            if(ex.input("in0",x)||ex.input("in1",y)||ex.input("in2",step)||
               ex.extract("327",flow)||ex.extract("332",mask)||flow.w!=fw||flow.h!=fh||flow.c!=4||mask.w!=fw||mask.h!=fh||mask.c!=1||flow.elemsize!=4||mask.elemsize!=4)return -2;
            for(int i=0;i<4;i++)ch[i]=flow.channel(i);
            ch[4]=mask.channel(0);
        }
    }
    const Picture& near=t<.5f?a:b;
    float sx=float(fw)/w,sy=float(fh)/h;
    #pragma omp parallel for num_threads(3)
    for(int j=0;j<h;j++) {
        byte* yp=f.p[0]+j*f.stride[0];
        byte* up=f.p[1]+(j/2)*f.stride[1];
        byte* vp=f.p[2]+(j/2)*f.stride[2];
        for(int i=0;i<w;i++){
            int rgb[3];
            if(mix){
                Grid cell((i+.5f)*sx-.5f,(j+.5f)*sy-.5f,fw,fh);
                Grid p(i+cell.get(ch[0],fw)/sx,j+cell.get(ch[1],fw)/sy,w,h);
                Grid q(i+cell.get(ch[2],fw)/sx,j+cell.get(ch[3],fw)/sy,w,h);
                float alpha=bound(cell.get(ch[4],fw),2);
                for(int c=0;c<3;c++)rgb[c]=int(p.get(a.pixels+c,a.info.stride,4)*alpha+q.get(b.pixels+c,b.info.stride,4)*(1-alpha)+.5f);
            }else{
                const byte* pixel=near.pixels+j*near.info.stride+4*i;
                for(int c=0;c<3;c++)rgb[c]=pixel[c];
            }
            int r=rgb[0],g=rgb[1],bl=rgb[2];
            yp[i*f.step[0]]=clamp(((66*r+129*g+25*bl+128)>>8)+16);
            if(!(i%2||j%2)){
                up[(i/2)*f.step[1]]=clamp(((-38*r-74*g+112*bl+128)>>8)+128);
                vp[(i/2)*f.step[2]]=clamp(((112*r-94*g-18*bl+128)>>8)+128);
            }
        }
    }
    return mix?1:0;
}

// Inverse map with monotonic quadratic edge compression. No mirror padding.
extern "C" JNIEXPORT jboolean JNICALL Java_studio_aipoint_mobile_Core_edge(JNIEnv* e,jclass,jobject first,jobject target,jfloatArray matrix){
    Picture a(e,first),out(e,target);
    if(!a.pixels||!out.pixels)return false;
    float m[9];e->GetFloatArrayRegion(matrix,0,9,m);
    const int w=out.info.width,h=out.info.height;
    const int sw=a.info.width,sh=a.info.height;
    float minx=m[2]+min(0.f,m[0]*(w-1))+min(0.f,m[1]*(h-1));
    float miny=m[5]+min(0.f,m[3]*(w-1))+min(0.f,m[4]*(h-1));
    float maxx=m[2]+max(0.f,m[0]*(w-1))+max(0.f,m[1]*(h-1));
    float maxy=m[5]+max(0.f,m[3]*(w-1))+max(0.f,m[4]*(h-1));
    if(minx>=0&&miny>=0&&maxx<=w-1&&maxy<=h-1)return false;
    auto fit=[](float v,float lo,float hi,float size){
        float range=max(1.f,(hi-lo)*.255f);
        if(lo<0 && v-lo<range){
            float t=1.f-(v-lo)/range;
            v+=min(-lo,range*.46f)*t*t;
        }
        if(hi>size && hi-v<range){
            float t=1.f-(hi-v)/range;
            v-=min(hi-size,range*.46f)*t*t;
        }
        return v;
    };
    #pragma omp parallel for num_threads(3)
    for(int j=0;j<h;j++){
        byte* o=out.pixels+j*out.info.stride;
        for(int i=0;i<w;i++){
            float x=fit(i*m[0]+j*m[1]+m[2],minx,maxx,w-1);
            float y=fit(i*m[3]+j*m[4]+m[5],miny,maxy,h-1);
            Grid g(x*sw/w,y*sh/h,sw,sh);
            for(int k=0;k<3;k++)*o++=(byte)(g.get(a.pixels+k,a.info.stride,4)+.5f);
            *o++=255;
        }
    }
    return true;
}
