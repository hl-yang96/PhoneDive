package org.phonedive.android;

import android.content.Context;
import android.graphics.PixelFormat;
import android.hardware.display.DisplayManager;
import android.hardware.display.VirtualDisplay;
import android.media.Image;
import android.media.ImageReader;
import android.os.*;

/**
 * Optional Shizuku v13 UserService. No general shell interface, input injection,
 * or display mirroring. The app keeps using its existing AccessibilityService.
 */
public final class WorkspaceService extends Binder {
    static final String NAME="PhoneDive Workspace";
    static final int GET_DISPLAY=IBinder.FIRST_CALL_TRANSACTION, DESTROY=16777115;
    // Android 15 DisplayManager flags, enforced by the system display service.
    private static final int TOUCH=1<<6, DESTROY_CONTENT=1<<8, TRUSTED=1<<10;
    private ImageReader sink;
    private VirtualDisplay workspace;
    private int id=-1;

    public WorkspaceService(Context app) {
        try {
            if(android.os.Process.myUid()!=2000)return;
            Context shell=app.createPackageContext("com.android.shell",0);
            if(shell.getApplicationInfo().uid!=android.os.Process.myUid())return;
            DisplayManager manager=shell.getSystemService(DisplayManager.class);
            sink=ImageReader.newInstance(576,1280,PixelFormat.RGBA_8888,3);
            sink.setOnImageAvailableListener(reader->{
                try(Image ignored=reader.acquireLatestImage()){}catch(IllegalStateException closed){}
            },new Handler(Looper.getMainLooper()));
            workspace=manager.createVirtualDisplay(NAME,576,1280,224,sink.getSurface(),
                DisplayManager.VIRTUAL_DISPLAY_FLAG_PUBLIC | DisplayManager.VIRTUAL_DISPLAY_FLAG_OWN_CONTENT_ONLY |
                TOUCH | DESTROY_CONTENT | TRUSTED);
            if(workspace!=null)id=workspace.getDisplay().getDisplayId();
        } catch(Exception unavailable){release();}
    }

    private void release(){
        id=-1;
        if(workspace!=null){workspace.release();workspace=null;}
        if(sink!=null){sink.close();sink=null;}
    }

    @Override protected boolean onTransact(int code,Parcel data,Parcel reply,int flags) throws RemoteException {
        if(code==DESTROY){release();System.exit(0);return true;}
        if(code==GET_DISPLAY && reply!=null){
            reply.writeNoException();
            reply.writeInt(id);
            return true;
        }
        return super.onTransact(code,data,reply,flags);
    }
}
