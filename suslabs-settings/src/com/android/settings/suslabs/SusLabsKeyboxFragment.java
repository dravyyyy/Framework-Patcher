package com.android.settings.suslabs;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.text.InputType;
import android.view.Gravity;
import android.widget.EditText;
import android.widget.LinearLayout;

import androidx.preference.Preference;
import androidx.preference.PreferenceCategory;
import androidx.preference.PreferenceScreen;

/**
 * Sus Labs v1.0.1 — Manage Keybox Sub-page.
 * Displays live X.509 validity & chain details and supports browsing keybox.xml via SAF.
 */
public class SusLabsKeyboxFragment extends BaseSusLabsFragment {

    private static final int REQ_BROWSE_KEYBOX = 4101;

    private Preference validityPref;
    private Preference chainPref;

    @Override
    protected String getPageTitle() {
        return "Manage keybox";
    }

    @Override
    protected void buildScreen(Context ctx, PreferenceScreen screen) {
        PreferenceCategory catState = addCategory(ctx, screen, "Keybox State");
        validityPref = addAction(ctx, catState,
                "Integrity & validity",
                "Checking...",
                () -> {
                    refreshStates();
                    postToast("Keybox validity refreshed");
                });
        chainPref = addAction(ctx, catState,
                "Certificate chain",
                "Checking...",
                () -> {
                    refreshStates();
                    postToast("Certificate chain refreshed");
                });

        PreferenceCategory catAct = addCategory(ctx, screen, "Import & Actions");
        addAction(ctx, catAct,
                "Browse keybox.xml file",
                "Pick any .xml keybox file from your device storage",
                this::openKeyboxBrowser);
        addAction(ctx, catAct,
                "Import from Downloads",
                "Quick-load /sdcard/Download/keybox.xml",
                () -> runAsync(() -> {
                    Context c = getContext();
                    if (c == null) return;
                    String msg = SusLabsStore.importKeyboxFromStorage(c);
                    postToast(msg);
                    refreshStates();
                }));
        addAction(ctx, catAct,
                "Paste custom keybox.xml",
                "Paste raw XML text directly inside Settings",
                this::showPasteKeyboxDialog);
        addAction(ctx, catAct,
                "Clear keybox",
                "Remove loaded keybox.xml from Settings.Global",
                () -> runAsync(() -> {
                    Context c = getContext();
                    boolean ok = c != null && SusLabsStore.clearKeyboxXml(c);
                    postToast(ok ? "Keybox cleared" : "Clear failed");
                    refreshStates();
                }));
    }

    private void openKeyboxBrowser() {
        try {
            Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT);
            intent.addCategory(Intent.CATEGORY_OPENABLE);
            intent.setType("*/*");
            startActivityForResult(intent, REQ_BROWSE_KEYBOX);
        } catch (Throwable t) {
            postToast("File browser unavailable — use Import from Downloads");
        }
    }

    @Override
    public void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == REQ_BROWSE_KEYBOX && resultCode == Activity.RESULT_OK && data != null) {
            final Uri uri = data.getData();
            if (uri != null) {
                runAsync(() -> {
                    Context c = getContext();
                    if (c == null) return;
                    String msg = SusLabsStore.importKeyboxFromUri(c, uri);
                    postToast(msg);
                    refreshStates();
                });
            }
        }
    }

    private void showPasteKeyboxDialog() {
        Activity act = getActivity();
        if (act == null) return;
        EditText input = new EditText(act);
        input.setHint("<AndroidAttestation>...</AndroidAttestation>");
        input.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        input.setMinLines(6);
        input.setMaxLines(12);
        input.setGravity(Gravity.TOP | Gravity.START);

        LinearLayout box = new LinearLayout(act);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(56, 28, 56, 12);
        box.addView(input);

        new AlertDialog.Builder(act)
                .setTitle("Paste keybox.xml")
                .setView(box)
                .setPositiveButton("Save", (d, w) -> {
                    final String xml = input.getText().toString();
                    runAsync(() -> {
                        Context c = getContext();
                        if (c == null) return;
                        String msg = SusLabsStore.saveKeyboxXml(c, xml);
                        postToast(msg);
                        refreshStates();
                    });
                })
                .setNegativeButton("Cancel", null)
                .show();
    }

    @Override
    protected void refreshStates() {
        runAsync(() -> {
            Context c = getContext();
            if (c == null) return;
            final String valStr = SusLabsStore.getKeyboxValidityTile(c);
            final String chainStr = SusLabsStore.getKeyboxChainTile(c);
            runUi(() -> {
                if (validityPref != null) validityPref.setSummary(valStr);
                if (chainPref != null) chainPref.setSummary(chainStr);
            });
        });
    }
}
