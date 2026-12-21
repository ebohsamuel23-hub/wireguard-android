/*
 * Copyright © 2017-2025 WireGuard LLC. All Rights Reserved.
 * SPDX-License-Identifier: Apache-2.0
 */
package com.wireguard.android.widget

import android.content.Context
import android.util.AttributeSet
import android.view.MotionEvent
import androidx.coordinatorlayout.widget.CoordinatorLayout
import kotlin.math.abs

/**
 * Intercepts deliberate horizontal swipes for switching between the Nexus pages
 * without replacing touch listeners on buttons, scroll views, or tunnel rows.
 */
class NexusSwipeCoordinatorLayout @JvmOverloads constructor(
    context: Context,
    attrs: AttributeSet? = null,
    defStyleAttr: Int = 0
) : CoordinatorLayout(context, attrs, defStyleAttr) {

    var onSwipeLeft: (() -> Unit)? = null
    var onSwipeRight: (() -> Unit)? = null

    private var downX = 0f
    private var downY = 0f
    private var isHorizontalSwipe = false

    override fun onInterceptTouchEvent(event: MotionEvent): Boolean {
        when (event.actionMasked) {
            MotionEvent.ACTION_DOWN -> {
                downX = event.x
                downY = event.y
                isHorizontalSwipe = false
            }

            MotionEvent.ACTION_MOVE -> {
                val dx = event.x - downX
                val dy = event.y - downY
                val threshold = 56f * resources.displayMetrics.density
                if (abs(dx) > threshold && abs(dx) > abs(dy) * 1.3f) {
                    isHorizontalSwipe = true
                    return true
                }
            }
        }
        return super.onInterceptTouchEvent(event)
    }

    override fun onTouchEvent(event: MotionEvent): Boolean {
        if (!isHorizontalSwipe) return super.onTouchEvent(event)

        when (event.actionMasked) {
            MotionEvent.ACTION_UP -> {
                val dx = event.x - downX
                isHorizontalSwipe = false
                if (dx < 0f) onSwipeLeft?.invoke() else onSwipeRight?.invoke()
            }

            MotionEvent.ACTION_CANCEL -> isHorizontalSwipe = false
        }
        return true
    }
}
