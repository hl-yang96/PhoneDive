package org.phonedive.android;

import android.content.*;
import android.content.pm.PackageManager;
import android.hardware.display.DisplayManager;
import android.os.*;
import android.view.Display;
import android.widget.Toast;
import rikka.shizuku.Shizuku;

/** Process-bound workspace. Never start a privileged service until the user opts in. */
final class LocalWorkspace implements ServiceConnection {
    static final String MANAGER="moe.shizuku.privileged.api";
    private static LocalWorkspace current;
    private final Context app;
    private final Handler main=new Handler(Looper.getMainLooper());
    private final Shizuku.UserServiceArgs args;
    private int id=-1;
    private boolean bound;

    private LocalWorkspace(Context app){
        this.app=app;
        args=new Shizuku.UserServiceArgs(new ComponentName(app,WorkspaceService.class))
            .daemon(false).version(24).processNameSuffix("workspace");
    }
    static boolean started(){return current!=null;}
    static boolean ready(){return current!=null && current.display()!=null;}
    private Display display(){
        if(id<=0)return null;
        Display d=app.getSystemService(DisplayManager.class).getDisplay(id);
        return d!=null && d.isValid() && d.getState()==Display.STATE_ON && WorkspaceService.NAME.equals(d.getName())?d:null;
    }
    static boolean owns(Display display){return ready() && current.id==display.getDisplayId();}
    static void start(Context context){
        if(current!=null)return;
        current=new LocalWorkspace(context.getApplicationContext());
        current.connect();
    }
    private final Shizuku.OnRequestPermissionResultListener permission=(code,result)->{
        if(code!=706 || current!=this)return;
        if(result==PackageManager.PERMISSION_GRANTED)bind();
        else fail("未授权，未开启副屏");
    };
    private void connect(){
        try{
            if(!Shizuku.pingBinder() || Shizuku.getVersion()<13 || Shizuku.getUid()!=2000){
                fail("请用无线调试启动 Shizuku 13 或更新版本，再重试");return;
            }
            if(Shizuku.checkSelfPermission()==PackageManager.PERMISSION_GRANTED){bind();return;}
            Shizuku.addRequestPermissionResultListener(permission);
            Shizuku.requestPermission(706);
            main.postDelayed(()->{if(current==this && !bound)fail("副屏授权已超时");},60000);
        }catch(Exception unavailable){fail("无法连接 Shizuku，请检查手机授权");}
    }
    private void bind(){
        try{
            Shizuku.removeRequestPermissionResultListener(permission);
            bound=true;
            Shizuku.bindUserService(args,this);
            main.postDelayed(()->{if(current==this && !ready())fail("系统未能创建独立副屏，主屏未被接管");},9000);
        }catch(Exception unavailable){fail("副屏服务启动失败");}
    }
    @Override public void onServiceConnected(ComponentName name,IBinder remote){
        if(current!=this)return;
        Parcel data=Parcel.obtain(), reply=Parcel.obtain();
        try{
            if(!remote.transact(WorkspaceService.GET_DISPLAY,data,reply,0))throw new RemoteException();
            reply.readException();
            id=reply.readInt();
            if(id<=0)throw new RemoteException();
            checkDisplay();
        }catch(Exception unavailable){fail("未能开启副屏，请检查系统兼容性与授权");}
        finally{data.recycle();reply.recycle();}
    }
    private void checkDisplay(){
        if(current!=this)return;
        if(display()==null){main.postDelayed(this::checkDisplay,180);return;}
        Toast.makeText(app,"本机副屏已连接，可发起后台任务",Toast.LENGTH_SHORT).show();
    }
    @Override public void onServiceDisconnected(ComponentName name){
        if(current==this)fail("本机副屏已断开");
    }
    private void fail(String reason){
        if(current!=this)return;
        stop();
        Toast.makeText(app,reason,Toast.LENGTH_LONG).show();
    }
    static void stop(){
        LocalWorkspace old=current;
        if(old==null)return;
        current=null;
        old.main.removeCallbacksAndMessages(null);
        Shizuku.removeRequestPermissionResultListener(old.permission);
        PhoneService s=PhoneService.instance;
        if(s!=null && s.secondaryActive)s.runner.stopTurn();
        try{if(old.bound)Shizuku.unbindUserService(old.args,old,true);}catch(Exception disconnected){}
    }
}
