package studio.aipoint.mobile;

/** Offline JVM checks. Compile together with Motion.java and Product.java. */
public final class MotionTest {
    static void require(boolean value,String what){
        if(!value)throw new AssertionError(what);
    }
    static double energy(double[] series){
        double sum=0;
        for(double v:series)sum+=v*v;
        return Math.sqrt(sum/series.length);
    }
    static void consensusCheck(){
        Motion m=new Motion(144,256);
        java.util.ArrayList<double[]> blocks=new java.util.ArrayList<>();
        for(int y=-80;y<=80;y+=40)for(int x=-40;x<=40;x+=20)
            blocks.add(new double[]{x,y,1,-.5});
        for(int k=0;k<5;k++)blocks.add(new double[]{0,10*k-20,3,.5});
        double[] shift={1.33,-.33};
        m.refineShift(blocks,shift,shift[0],shift[1],0,0);
        require(Math.hypot(shift[0]-1,shift[1]+.5)<.05,"moving foreground");
        for(double[] a:blocks){a[0]*=.05;a[1]*=.05;}
        shift[0]=1.33;shift[1]=-.33;
        m.refineShift(blocks,shift,shift[0],shift[1],0,0);
        require(shift[0]==1.33&&shift[1]==-.33,"insufficient spatial support");
    }
    static void impactBudget(int fps){
        Motion m=new Motion(144,256);
        int n=5*fps;
        double[] times=new double[n],track=new double[n];
        for(int i=0;i<n;i++){
            times[i]=i/(double)n;
            m.path.add(new double[8]);
        }
        m.setTimes(times,5000);
        for(double range:new double[]{.04,.08,.12,.21,.5}){
            for(int i=0;i<n;i++){
                double t=i/(double)fps;
                track[i]=range*Math.sin(9*t)*Math.exp(-Math.pow((t-2.5)/.6,2))+.05*t;
                m.path.get(i)[0]=144*track[i];
            }
            double peak=0;
            for(int i=0;i<n;i++)peak=Math.max(peak,Math.abs(track[i]-m.trend(track,i,(int)Math.round(.63*fps),0)));
            double cap=1/Math.max(1/1.19,1-2*peak);
            double[][] result=m.solve(Motion.IMPACT,100);
            for(double[] a:result){
                require(a[3]<=cap+1e-7&&Math.abs(a[3]-result[0][3])<1e-9,"fixed crop budget");
                require(Math.abs(a[0])<=(a[3]-1)*.5+1e-7,"safe wide correction");
            }
        }
    }
    static void wideCheck(){
        Motion m=new Motion(216,384);
        int[] image=new int[216*384],shifted=new int[216*384];
        java.util.Random random=new java.util.Random(2026);
        for(int i=0;i<image.length;i++)image[i]=random.nextInt(256);
        for(int i=0;i<image.length-14;i++)shifted[i+14]=image[i];
        m.add(image);
        m.add(image);
        require(Math.abs(m.path.get(1)[0])<.01,"ordinary fine proxy");
        m.add(shifted);
        require(Math.abs(m.path.get(2)[0]-14)<.15,"large kick at fine resolution");
    }
    static void lidCheck(){
        Product product=new Product(144,256);
        Motion motion=new Motion(144,256);
        int n=90;
        for(int i=0;i<n;i++){
            int[] pixels=new int[144*256];
            double angle=.14+.022*Math.sin(i*.55);
            double c=Math.cos(angle),s=Math.sin(angle),k=1+.026*Math.sin(i*.39);
            for(int y=60;y<126;y++)for(int x=15;x<135;x++){
                double dx=x+.5-72,dy=y+.5-89;
                double u=(c*dx+s*dy)/(34*k),v=(-s*dx+c*dy)/(13*k);
                if(u*u+v*v<=1)pixels[y*144+x]=0xffed2222;
            }
            product.add(pixels,new java.util.ArrayList<>());
            motion.path.add(new double[8]);
        }
        product.track(new double[]{.19,.25,.62,.53},false,35,8,82);
        double[][] fit=product.lidPath(motion,8,82);
        require(fit!=null&&fit[0].length==74,"tilted cap inside retained range");
        require(Math.abs(fit[0][27]-72)<.6&&Math.abs(fit[1][27]-89)<.6,"rim centre");
        require(Math.abs(product.rim[27][7]-.14)<.04,"rim angle");
        double[][] poses=product.solve(motion,5,100,8,82);
        double energy=0;
        for(int i=8;i<82;i++)energy+=Math.pow(poses[i][2]+.022*Math.sin(i*.55),2);
        require(Math.sqrt(energy/74)<.01,"measured roll beats fixed camera");
        product.rim[10][8]+=.13;
        require(product.lidPath(motion,8,82)!=null,"single diameter glitch");
        for(int i=14;i<24;i++)product.rim[i]=null;
        require(product.lidPath(motion,8,82)==null,"occlusion fallback");
        int[] pixels=new int[144*256];
        for(int j=65;j<90;j++)for(int i=24;i<112;i++)pixels[j*144+i]=0xffed2222;
        Product box=new Product(144,256);
        box.add(pixels,new java.util.ArrayList<>());
        double[] rect=box.anchor(box.hues.get(0),68,77,110,48,0,true);
        require(rect!=null&&rect.length==5,"rectangle is not a lid");
    }
    static void rigidCheck(int fps){
        int n=4*fps;
        Motion m=new Motion(144,256);
        Product product=new Product(144,256);
        product.trackedHi=n;product.quality=1;product.centers=new double[n][5];
        double[] t=new double[n];
        for(int i=0;i<n;i++){
            double wave=Math.sin(i*4*Math.PI/fps);
            t[i]=i/(double)n;
            double[] a=new double[8];a[2]=.003*wave;a[6]=-.003*wave;
            m.path.add(a);
            product.centers[i]=new double[]{36+72*t[i],128,1,1,1};
        }
        m.setTimes(t,4000);
        require(energy(product.subjectRoll(m,0,n))<1e-8,"reject incompatible roll");
        for(int i=0;i<n;i++){
            double[] a=m.path.get(i);
            a[2]=a[6]=.016*Math.sin(i*4*Math.PI/fps);
            a[3]=a[7]=.035*Math.sin(i*3*Math.PI/fps);
        }
        require(energy(product.subjectRoll(m,0,n))>.008,"preserve genuine measured roll");
        for(boolean lid:new boolean[]{false,true}){
            product.lid=lid;
            double[][] locked=product.solve(m,5,100,0,n);
            for(double[] a:locked){
                require(a[3]>=1&&a[3]<=(lid?1.31:1.23)+1e-8,"include depth in zoom limit");
                double r=Math.abs(a[2]),ratio=256./144;
                double offset=Math.max(Math.abs(a[0]),Math.abs(a[1]));
                require(2*offset*(1+ratio*r)+1+ratio*r<=a[3]+(lid?.115:.0001),"edge room");
            }
        }

    }
    static void subjectCheck(int fps){
        int n=3*fps;
        Motion m=new Motion(144,256);
        Product product=new Product(144,256);
        double[] stamps=new double[n],signal=new double[n],residual=new double[n];
        product.trackedHi=n;product.quality=1;product.centers=new double[n][5];
        for(int i=0;i<n;i++){
            m.path.add(new double[8]);
            stamps[i]=(double)i/n;
            signal[i]=.022*Math.sin(2*Math.PI*1.9*i/fps);
            double z=Math.exp(signal[i]);
            product.centers[i]=new double[]{72,128,z,z,1};
        }
        m.setTimes(stamps,3000);
        require(product.recommend(m,0,n)==5,"selected depth takes precedence");
        double[][] result=product.solve(m,5,100,0,n);
        double mean=0;
        for(double[] pose:result)mean+=Math.log(pose[3])/n;
        for(int i=0;i<n;i++){
            residual[i]=signal[i]+Math.log(result[i][3])-mean;
            require(result[i][3]>=.999999,"zoom must cover frame");
        }
        require(energy(residual)<energy(signal)*.54,"independent subject depth");
        // Changing the width alone is not evidence of a camera push.
        for(double[] c:product.centers)c[3]=1;
        for(double z:product.depth(m,0,n))require(Math.abs(z)<.003,"silhouette shear");
        for(double[] c:product.centers)c[2]=1;
        for(int mode=0;mode<Motion.MODES.length;mode++)
            for(double[] pose:product.solve(m,mode,100,0,n))
                require(Math.abs(pose[3]-1)<1e-9,"no crop on a still shot");
        require(product.recommend(m,0,n)==4,"selected subject stays locked");
        int gap=fps/2;
        for(int i=fps;i<fps+gap;i++)product.centers[i][4]=0;
        product.quality=1.-(double)gap/n;
        require(product.lostAt(m,0,n)==fps&&product.weak(m,0,n),"sustained loss despite high mean");
        require(product.recommend(m,0,n)==0,"avoid suggesting a lost lock");
        require(!product.weak(m,0,fps)&&product.lostAt(m,2*fps,n)==-1,"exclude discarded loss");
        for(int i=fps;i<fps+gap;i++)product.centers[i][4]=1;
        // An irregularly sampled pan is still linear in time, not in index.
        for(int i=0;i<n;i++){
            stamps[i]=(i+(i%2)*.27)/n;
            m.path.get(i)[0]=m.path.get(i)[4]=stamps[i]*74;
        }
        m.setTimes(stamps,3000);
        for(int mode:new int[]{0,1,2,4,5,Motion.IMPACT})
            for(double[] pose:m.solve(mode,100,fps,n))
                require(Math.abs(pose[0])<1e-7,"variable frame rate pan, including ends");
    }
    public static void main(String[] args){
        consensusCheck();
        wideCheck();
        lidCheck();
        for(int fps:new int[]{24,30,60}){
            rigidCheck(fps);
            subjectCheck(fps);
            impactBudget(fps);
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
        System.out.println("PASS: cap, occlusion, pan, impact, trim, edges, lock, gain and zoom at 24/30/60 Hz");
    }
}
