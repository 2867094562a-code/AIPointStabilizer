package studio.aipoint.mobile;

import java.util.Arrays;
import java.util.ArrayList;

/** Bounded block matching, local robust similarity, and a fixed crop. No Android dependencies. */
public final class Motion {
    public static final String[] MODES = {"手持轻稳","步行强稳","横移跟拍","定机位","商品居中","抑制推拉","急抖修复"};
    public final int w,h;
    public final ArrayList<double[]> path = new ArrayList<>();
    private int[] previous;
    ArrayList<double[]> latest=new ArrayList<>();
    public Motion(int width,int height){w=width;h=height;}

    public static double limit(double x,double m){return Math.max(-m,Math.min(m,x));}
    private static double median(double[] v,int n){
        Arrays.sort(v,0,n);
        return (v[(n-1)/2]+v[n/2])*.5;
    }
    private int cost(int[] a,int[] b,int p,int offset){
        int total=0;
        for(int j=-4;j<=4;j+=2) for(int i=-4;i<=4;i+=2){
            int k=p+j*w+i;
            total+=Math.abs(a[k]-b[k+offset]);
        }
        return total;
    }
    private static double parabola(int left,int center,int right){
        return limit(.5*(left-right)/Math.max(1,left+right-2*center),.5);
    }
    public void add(int[] frame) {
        if(frame.length!=w*h) throw new IllegalArgumentException();
        double[] next=path.isEmpty()?new double[8]:path.get(path.size()-1).clone();
        if(previous!=null){
            ArrayList<double[]> pts=new ArrayList<>();
            int margin=16;
            for(int y=margin;y<h-margin;y+=Math.max(10,h/15)){
                for(int x=margin;x<w-margin;x+=Math.max(10,w/15)){
                    int p=y*w+x;
                    if(cost(previous,previous,p,2)+cost(previous,previous,p,2*w)<260)continue;
                    int best=Integer.MAX_VALUE,bx=0,by=0;
                    for(int pass=0;pass<2;pass++){
                        int d=pass==0?8:2,step=pass==0?2:1,xx=bx,yy=by;
                        for(int j=yy-d;j<=yy+d;j+=step)for(int i=xx-d;i<=xx+d;i+=step){
                            int score=cost(previous,frame,p,j*w+i)+Math.abs(j)+Math.abs(i);
                            if(score<best){best=score;bx=i;by=j;}
                        }
                    }
                    if(best>700) continue;
                    int o=by*w+bx,c=cost(previous,frame,p,o);
                    double u=bx+parabola(cost(previous,frame,p,o-1),c,cost(previous,frame,p,o+1));
                    double v=by+parabola(cost(previous,frame,p,o-w),c,cost(previous,frame,p,o+w));
                    pts.add(new double[]{x-w*.5,y-h*.5,u,v});
                }
            }
            latest=pts;fit(pts,next,0);fit(pts,next,4);
        }
        path.add(next);previous=frame;
    }

    private void fit(ArrayList<double[]> pts,double[] out,int k) {
        int n=0;
        double[] xs=new double[pts.size()],ys=new double[pts.size()];
        for(double[] p:pts)if(k==0 || Math.abs(p[0])<w*.29 && Math.abs(p[1])<h*.25){
            xs[n]=p[2];ys[n++]=p[3];
        }
        if(n<4){
            if(k==4){
                double[] prev=path.get(path.size()-1);
                for(int i=0;i<4;i++)out[4+i]+=out[i]-prev[i];
            }
            return;
        }
        double dx=median(xs,n),dy=median(ys,n);
        double ax=0,ay=0,ux=0,uy=0,den=0,zoom=0,roll=0;int count=0;
        for(double[] p:pts){
            if(k==4&&(Math.abs(p[0])>=w*.29||Math.abs(p[1])>=h*.25))continue;
            if(Math.hypot(p[2]-dx,p[3]-dy)>3.5)continue;
            ax+=p[0];ay+=p[1];ux+=p[2];uy+=p[3];
            den+=p[0]*p[0]+p[1]*p[1];
            zoom+=p[0]*p[2]+p[1]*p[3];roll+=p[0]*p[3]-p[1]*p[2];count++;
        }
        if(count<4)return;
        den-=(ax*ax+ay*ay)/count;
        double z=limit((zoom-(ax*ux+ay*uy)/count)/Math.max(1,den),.03);
        double r=limit((roll-(ax*uy-ay*ux)/count)/Math.max(1,den),.05);
        out[k]+=(ux-z*ax+r*ay)/count;out[k+1]+=(uy-z*ay-r*ax)/count;
        out[k+2]+=r;out[k+3]+=z;
    }

    static final int IMPACT=6;
    // Actual sample rate may be 24, 30 or 60 Hz. Keep filter time in seconds.
    double rate=30;
    void setTimes(double[] times,int durationMs){
        stamps=times;
        if(times.length>1&&durationMs>0){
            double dt=(times[times.length-1]-times[0])*durationMs*.001;
            if(dt>0)rate=Math.max(8,Math.min(60,(times.length-1)/dt));
        }
    }

    // Local linear fit with a truncated symmetric window. Unlike averaging
    // positions it leaves a constant-velocity move unchanged at both ends.
    static double trend(double[] x,int i,int radius){
        double s=0,u=0,v=0,a=0,b=0;
        for(int j=Math.max(0,i-radius);j<=Math.min(x.length-1,i+radius);j++){
            double t=j-i,w=radius+1-Math.abs(t);
            s+=w;u+=w*t;v+=w*t*t;a+=w*x[j];b+=w*t*x[j];
        }
        double det=s*v-u*u;
        return det<1e-8?x[i]:(v*a-u*b)/det;
    }

    int recommend(int lo,int hi){
        if(hi-lo<4)return 0;
        int n=hi-lo,r=Math.max(2,(int)Math.round(.34*rate));
        double[][] x=new double[4][n];
        double[] error=new double[4];
        for(int i=0;i<n;i++){
            double[] p=path.get(i+lo);
            x[0][i]=p[0]/w;x[1][i]=p[1]/h;x[2][i]=p[2];x[3][i]=p[3];
        }
        double peak=0;
        for(int axis=0;axis<4;axis++){
            double last=0;
            for(int i=0;i<n;i++){
                double delta=x[axis][i]-trend(x[axis],i,r);
                error[axis]+=delta*delta;
                if(axis<2&&i>0)peak=Math.max(peak,Math.abs(delta-last)*rate);
                last=delta;
            }
            error[axis]=Math.sqrt(error[axis]/n);
        }
        if(peak>.53)return IMPACT;
        if(error[3]>Math.max(.005,1.4*Math.max(error[0],error[1])))return 5;
        if(error[1]>.003||error[2]>.008)return 1;
        if(Math.abs(x[0][n-1]-x[0][0])>.17&&error[0]<.009)return 2;
        return error[0]>.006?1:0;
    }

    // Filter the detector's slow disagreement with the camera, not the
    // camera movement itself. This keeps fast impulses aligned with the clip.
    double[][] subjectPath(double[][] centers,int lo,int hi){
        int n=hi-lo,r=Math.max(2,(int)Math.round(.38*rate));
        double[][] result=new double[n][2];
        for(int axis=0;axis<2;axis++){
            double[] rel=new double[n];
            for(int i=0;i<n;i++)rel[i]=centers[i+lo][axis]-path.get(i+lo)[axis];
            for(int i=0;i<n;i++){
                double diff=trend(rel,i,r)-rel[i];
                result[i][axis]=centers[i+lo][axis]+diff;
            }
        }
        return result;
    }

    // Translation only. Fixed zoom, no extra roll, mirrored borders or breathing.
    double[][] impact(int strength,int lo,int hi,double[][] centers){
        if(lo<0||hi>path.size()||lo>=hi)throw new IllegalArgumentException("片段缺少有效帧");
        int n=hi-lo,r=Math.max(2,(int)Math.round(.63*rate));
        double[][] result=new double[n][4];
        double[][] subject=centers==null?null:subjectPath(centers,lo,hi);
        double peak=0;
        for(int axis=0;axis<2;axis++){
            double[] x=new double[n];
            double mn=Double.POSITIVE_INFINITY,mx=Double.NEGATIVE_INFINITY;
            for(int i=0;i<n;i++){
                x[i]=(subject==null?path.get(lo+i)[axis]:subject[i][axis])/(axis==0?w:h);
                mn=Math.min(mn,x[i]);mx=Math.max(mx,x[i]);
            }
            for(int i=0;i<n;i++){
                double target=subject==null?trend(x,i,r):(mn+mx)*.5;
                double d=(target-x[i])*strength*.01;
                result[i][axis]=d;peak=Math.max(peak,Math.abs(d));
            }
        }
        double z=1/Math.max(1/1.19,1-2*peak);
        double bound=(1-1/z)*.5;
        // Steer around upcoming crop limits, then enforce the hard bound.
        for(int axis=0;axis<2;axis++){
            // A feasible bias interval at each frame limits how quickly
            // we must reframe. Search for the lowest feasible speed.
            double[] lower=new double[n],upper=new double[n],bias=new double[n];
            double slow=0,fast=2*peak;
            for(int pass=0;pass<=13;pass++){
                double speed=pass==13?fast*1.08:(slow+fast)*.5;
                boolean ok=true;
                for(int i=0;i<n;i++){
                    double d=result[i][axis];
                    lower[i]=-bound-d;upper[i]=bound-d;
                    if(i>0){
                        lower[i]=Math.max(lower[i],lower[i-1]-speed);
                        upper[i]=Math.min(upper[i],upper[i-1]+speed);
                    }
                    if(lower[i]>upper[i]+1e-12)ok=false;
                }
                if(ok)fast=speed;else slow=speed;
            }
            for(int i=n-1;i>=0;i--){
                if(i+1<n){
                    lower[i]=Math.max(lower[i],lower[i+1]-fast);
                    upper[i]=Math.min(upper[i],upper[i+1]+fast);
                }
                bias[i]=Math.max(lower[i],Math.min(upper[i],0));
            }
            for(int pass=0;pass<3;pass++){
                double[] next=new double[n];
                for(int i=0;i<n;i++){
                    double d=trend(bias,i,Math.max(2,r/(pass+1)));
                    next[i]=Math.max(lower[i],Math.min(upper[i],d));
                }
                bias=next;
            }
            for(int i=0;i<n;i++){
                result[i][axis]=(result[i][axis]+bias[i])*z;result[i][3]=z;
            }
        }
        return result;
    }

    /** Output is x/y as fractions, radians and zoom about the image centre. */
    public double[][] solve(int mode,int strength){
        return solve(mode,strength,0,path.size());
    }
    // Select the half-open interval by presentation time, including irregular proxies.
    int[] range(double start,double end,int ms){
        int lo=0,hi=stamps.length;
        while(lo<hi&&stamps[lo]*ms*.001+1e-7<start)lo++;
        while(hi>lo&&stamps[hi-1]*ms*.001+1e-7>=end)hi--;
        return new int[]{lo,hi};
    }
    double[][] solve(int mode,int strength,int lo,int hi){
        if(lo<0||hi>path.size()||lo>=hi)throw new IllegalArgumentException("片段缺少有效帧");
        if(mode==IMPACT)return impact(strength,lo,hi,null);
        int n=hi-lo,k=(mode>=4?4:0);
        int radius=Math.max(2,(int)Math.round(new int[]{4,10,7,25,10,6}[mode]*rate/30));
        double cap=new double[]{1.065,1.15,1.10,1.17,1.14,1.10}[mode];
        double[][] result=new double[n][4];
        double fraction=strength/100.;
        double[] depth=new double[n];
        for(int i=0;i<n;i++)depth[i]=path.get(lo+i)[k+3];
        for(int i=0;i<n;i++){
            double[] a=result[i];
            double sum=0;
            for(int j=Math.max(0,i-radius);j<=Math.min(n-1,i+radius);j++){
                double f=radius+1-Math.abs(j-i);
                for(int l=0;l<4;l++)
                    a[l]+=f*(path.get(lo+(mode==3?0:j))[k+l]-path.get(lo+i)[k+l]);
                sum+=f;
            }
            for(int l=0;l<4;l++)a[l]*=fraction/sum;
            if(mode==2)a[0]*=.26;
            if(mode==5){a[0]*=.34;a[1]*=.34;}
            a[2]=limit(a[2],.036);
            // A steady approach should not create a pulse at a trim boundary.
            a[3]=(mode==4 || mode==5)?limit((trend(depth,i,radius)-depth[i])*fraction,mode==5?.055:.028):0;
        }
        double crop=1;
        double aspect=Math.max((double)w/h,(double)h/w);
        for(double[] a:result){
            double span=Math.cos(a[2])+Math.abs(Math.sin(a[2]))*aspect;
            double t=Math.max(Math.abs(a[0])/w,Math.abs(a[1])/h);
            crop=Math.max(crop,Math.min(cap,(span+2*t)/Math.exp(a[3])));
        }
        for(double[] a:result){
            double z=crop*Math.exp(a[3]);
            a[2]=limit(a[2],Math.max(0,(z-1)/aspect));
            double free=Math.max(0,(z-1-Math.abs(a[2])*aspect)*.5/(1+aspect*Math.abs(a[2])));
            a[0]=limit(a[0]/w,free);a[1]=limit(a[1]/h,free);a[3]=Math.max(1,z);
        }
        return result;
    }
    double[] stamps;
    public double[] sample(double[][] values,double u){
        double t=Math.max(0,Math.min(1,u))*(values.length-1);
        if(stamps!=null&&stamps.length==values.length){
            int k=Arrays.binarySearch(stamps,u);
            if(k>=0)t=k;
            else{
                k=-k-1;
                t=k==0?0:k==stamps.length?k-1:k-1+(u-stamps[k-1])/(stamps[k]-stamps[k-1]);
            }
        }
        int i=(int)t,j=Math.min(i+1,values.length-1);
        double[] a=new double[values[0].length];
        for(int l=0;l<a.length;l++)a[l]=values[i][l]+(values[j][l]-values[i][l])*(t-i);
        return a;
    }
    public String stats(){
        double x=0,y=0,z=0,r=0;
        for(int i=1;i<path.size();i++){
            double[] a=path.get(i),b=path.get(i-1);
            x+=Math.abs(a[0]-b[0])/w;y+=Math.abs(a[1]-b[1])/h;
            z+=Math.abs(a[7]-b[7]);r+=Math.abs(a[2]-b[2]);
        }
        return "samples="+path.size()+", total abs dx/width="+x+", dy/height="+y+", roll(rad)="+r+", center log zoom="+z;
    }
}
