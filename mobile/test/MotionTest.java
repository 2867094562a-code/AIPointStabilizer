package studio.aipoint.mobile;

/** Offline JVM checks. Compile together with Motion.java and Product.java. */
public final class MotionTest {
    static void require(boolean value,String what){
        if(!value)throw new AssertionError(what);
    }
    public static void main(String[] args){
        for(int fps:new int[]{24,30,60}){
            Motion m=new Motion(144,256);
            int n=4*fps;
            double[] times=new double[n];
            for(int i=0;i<n;i++){
                double t=(double)i/fps;
                times[i]=t*.25;
                m.path.add(new double[]{12*t,0,0,0,12*t,0,0,0});
            }
            m.setTimes(times,4000);
            require(Math.abs(m.rate-fps)<1e-5,"actual sampling rate");
            require(m.recommend(0,n)==2,"steady pan");
            for(double[] row:m.solve(Motion.IMPACT,100))
                require(Math.abs(row[0])<1e-7&&Math.abs(row[3]-1)<1e-7,"linear endpoints");
            for(int i=0;i<n;i++){
                double dt=(i/(double)fps-1.0)/.063;
                m.path.get(i)[1]=16*Math.exp(-dt*dt);
            }
            require(m.recommend(0,n)==Motion.IMPACT,"impact");
            require(m.recommend(2*fps,n)==0,"excluded shock");
            double[][] result=m.solve(Motion.IMPACT,100);
            double prev=0,max=0;
            for(int i=0;i<n;i++){
                double[] a=result[i];
                require(a[3]<=1.190001&&a[3]>=1&&a[2]==0,"rigid crop");
                require(Math.abs(a[1])<=(a[3]-1)*.5+1e-7,"safe vertical edge");
                double y=m.path.get(i)[1]*a[3]+a[1]*256;
                if(i>0)max=Math.max(max,Math.abs(y-prev));
                prev=y;
            }
            require(max<1.6,"remaining impulse");
            for(int mode=0;mode<Motion.MODES.length;mode++)
                for(double[] a:m.solve(mode,0))
                    require(a[0]==0&&a[1]==0&&a[2]==0&&a[3]==1,"zero strength");
            Product subject=new Product(144,256);
            subject.trackedHi=n;subject.centers=new double[n][5];
            for(int i=0;i<n;i++)subject.centers[i]=new double[]{72,128+m.path.get(i)[1],1,1,1};
            subject.centers[fps][0]+=8;
            double[][] locked=subject.solve(m,Motion.IMPACT,100,0,n);
            require(Math.abs(locked[fps][0]-locked[fps-1][0])<.006,"one-frame colour glitch");
            for(int i=0;i<n;i++){
                double[] x=m.path.get(i);
                x[0]=x[1]=0;
                x[3]=x[7]=Math.sin(i*12.56637/fps)*.024;
            }
            require(m.recommend(0,n)==5,"depth");
        }
        System.out.println("PASS: pan, impact, trim, edges, lock, gain and zoom at 24/30/60 Hz");
    }
}
