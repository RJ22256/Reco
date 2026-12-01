package com.rj.reco;

import android.content.Context;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

/** Access to the Python recording engine (reco.py). */
final class Engine {
    private static PyObject module;

    static synchronized PyObject get(Context ctx) {
        if (module == null) {
            if (!Python.isStarted()) {
                Python.start(new AndroidPlatform(ctx.getApplicationContext()));
            }
            module = Python.getInstance().getModule("reco");
        }
        return module;
    }

    private Engine() {
    }
}
