package studio.aipoint.mobile;

import java.util.ArrayList;
import java.util.Collections;

/** Local proposals. The user confirms the subject before any tracking starts. */
final class Subjects {
    static final class Pick {
        final String title;
        final double[] box;
        final double score;
        Pick(String title,double[] box,double score){this.title=title;this.box=box;this.score=score;}
    }
    static void propose(ArrayList<Pick> picks,String title,int l,int t,int r,int b,int w,int h,double weight){
        double area=(r-l)*(b-t)/(double)(w*h);
        double dist=Math.hypot((l+r)*.5/w-.5,(t+b)*.5/h-.45);
        if(area<.005||area>.65||dist>.44||Math.min(r-l,b-t)<6)return;
        int pad=Math.max(2,Math.min(r-l,b-t)/16);
        l=Math.max(0,l-pad);t=Math.max(0,t-pad);r=Math.min(w,r+pad);b=Math.min(h,b+pad);
        picks.add(new Pick(title,new double[]{(double)l/w,(double)t/h,(double)(r-l)/w,(double)(b-t)/h},
            weight*Math.pow(Math.min(.14,area),.42)/(1+18*dist*dist)));
    }
    static ArrayList<Pick> find(Product product,int frame){
        byte[] hue=product.hues.get(frame);
        int w=product.w,h=product.h;
        int[] q=new int[hue.length],seen=new int[hue.length];
        ArrayList<Pick> picks=new ArrayList<>();
        for(int c=0;c<60;c+=5){
            ArrayList<int[]> parts=new ArrayList<>();
            for(int id=0;id<hue.length;id++){
                if(hue[id]<0||seen[id]==c+1||Product.diff(hue[id],c)>4)continue;
                int n=1,l=w,r=0,t=h,b=0;
                seen[id]=c+1;q[0]=id;
                for(int i=0;i<n;i++){
                    int x=q[i]%w,y=q[i]/w;
                    l=Math.min(l,x);r=Math.max(r,x);t=Math.min(t,y);b=Math.max(b,y);
                    for(int a=Math.max(0,y-1);a<=Math.min(h-1,y+1);a++)
                        for(int j=Math.max(0,x-1);j<=Math.min(w-1,x+1);j++){
                            int k=a*w+j;
                            if(seen[k]!=c+1&&hue[k]>=0&&Product.diff(hue[k],c)<=4){seen[k]=c+1;q[n++]=k;}
                        }
                }
                r++;b++;
                if(l==0||t==0||b==h||r==w||n<.003*w*h||n<.25*(r-l)*(b-t))continue;
                int dx=r-l,dy=b-t;
                String label=dx>dy*1.4?"瓶盖 / 标签":dy>dx*1.15?"包装主体":"色彩主体";
                propose(picks,label,l,t,r,b,w,h,n>.48*dx*dy?1.3:1);
                for(int[] p:parts){
                    int width=p[2]-p[0];
                    if(t>=p[3]&&t-p[3]<.65*Math.max(dy,p[3]-p[1])&&Math.abs(l+r-p[2]-p[0])<Math.min(width,dx)*.9&&
                        width<1.8*dx&&width>.55*dx)
                        propose(picks,"包装主体",Math.min(l,p[0]),p[1],Math.max(r,p[2]),b,w,h,2);
                }
                parts.add(new int[]{l,t,r,b});
            }
        }
        Collections.sort(picks,(a,b)->Double.compare(b.score,a.score));
        ArrayList<Pick> result=new ArrayList<>();
        for(Pick p:picks){
            boolean duplicate=false;
            double[] a=p.box;
            for(Pick old:result){
                double[] b=old.box;
                double shared=1;
                for(int j=0;j<2;j++)shared*=Math.max(0,Math.min(a[j]+a[j+2],b[j]+b[j+2])-Math.max(a[j],b[j]));
                if(shared>.56*(a[2]*a[3]+b[2]*b[3]-shared))duplicate=true;
            }
            if(!duplicate)result.add(p);
            if(result.size()>=4)break;
        }
        return result;
    }
}
