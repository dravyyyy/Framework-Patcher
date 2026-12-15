package androidx.fragment.app;

import android.content.Context;
import android.content.Intent;
import android.os.Bundle;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;

public class Fragment {
    public Fragment() {}
    public Context getContext() { return null; }
    public FragmentActivity getActivity() { return null; }
    public void onCreate(Bundle savedInstanceState) {}
    public View onCreateView(LayoutInflater inflater, ViewGroup container, Bundle savedInstanceState) { return null; }
    public void onResume() {}
    public void onDestroy() {}
    public void startActivityForResult(Intent intent, int requestCode) {}
    public void onActivityResult(int requestCode, int resultCode, Intent data) {}
}
