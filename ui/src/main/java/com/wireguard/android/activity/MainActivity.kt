/*
 * Copyright © 2017-2025 WireGuard LLC. All Rights Reserved.
 * SPDX-License-Identifier: Apache-2.0
 */
package com.wireguard.android.activity

import android.content.Intent
import android.os.Bundle
import android.view.Menu
import android.view.MenuItem
import android.view.MotionEvent
import android.view.View
import android.widget.TextView
import androidx.activity.OnBackPressedCallback
import androidx.activity.addCallback
import androidx.appcompat.app.ActionBar
import androidx.fragment.app.Fragment
import androidx.fragment.app.FragmentManager
import androidx.fragment.app.FragmentTransaction
import androidx.fragment.app.commit
import com.wireguard.android.R
import com.wireguard.android.fragment.NexusConnectionFragment
import com.wireguard.android.fragment.NexusNotificationsFragment
import com.wireguard.android.fragment.TunnelDetailFragment
import com.wireguard.android.fragment.TunnelEditorFragment
import com.wireguard.android.fragment.TunnelListFragment
import com.wireguard.android.model.ObservableTunnel

/** Main NEXUS activity with persistent three-destination navigation. */
class MainActivity : BaseActivity(), FragmentManager.OnBackStackChangedListener {
    private var actionBar: ActionBar? = null
    private var isTwoPaneLayout = false
    private var backPressedCallback: OnBackPressedCallback? = null
    private var swipeStartX = 0f
    private var swipeStartY = 0f
    private var currentPage = PAGE_HOME

    private fun handleBackPressed() {
        val count = supportFragmentManager.backStackEntryCount
        if (count > 0) {
            supportFragmentManager.popBackStack()
            if (count == 1) selectedTunnel = null
        } else if (currentPage != PAGE_HOME) {
            showPage(PAGE_HOME)
        } else {
            finish()
        }
    }

    override fun onBackStackChanged() {
        val count = supportFragmentManager.backStackEntryCount
        backPressedCallback?.isEnabled = true
        actionBar?.setDisplayHomeAsUpEnabled(count > 0)
        findViewById<View?>(R.id.nexus_bottom_navigation)?.visibility =
            if (count > 0) View.GONE else View.VISIBLE
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.main_activity)
        actionBar = supportActionBar
        isTwoPaneLayout = findViewById<View?>(R.id.master_detail_wrapper) != null
        supportFragmentManager.addOnBackStackChangedListener(this)
        backPressedCallback = onBackPressedDispatcher.addCallback(this) { handleBackPressed() }

        findViewById<TextView>(R.id.nexus_nav_home).setOnClickListener { showPage(PAGE_HOME) }
        findViewById<TextView>(R.id.nexus_nav_connection).setOnClickListener { showPage(PAGE_CONNECTION) }
        findViewById<TextView>(R.id.nexus_nav_notifications).setOnClickListener { showPage(PAGE_NOTIFICATIONS) }
        currentPage = savedInstanceState?.getInt(STATE_PAGE, PAGE_HOME) ?: PAGE_HOME
        if (savedInstanceState == null && currentPage != PAGE_HOME) showPage(currentPage, addToHistory = false)
        updateNavigation()
        onBackStackChanged()
    }

    private fun pageFragment(page: Int): Fragment = when (page) {
        PAGE_CONNECTION -> NexusConnectionFragment()
        PAGE_NOTIFICATIONS -> NexusNotificationsFragment()
        else -> TunnelListFragment()
    }

    private fun showPage(page: Int, addToHistory: Boolean = false) {
        if (page !in PAGE_HOME..PAGE_NOTIFICATIONS || page == currentPage &&
            supportFragmentManager.backStackEntryCount == 0) return
        if (supportFragmentManager.isStateSaved) return
        supportFragmentManager.popBackStackImmediate(null, FragmentManager.POP_BACK_STACK_INCLUSIVE)
        supportFragmentManager.commit {
            setCustomAnimations(
                R.anim.nexus_page_enter,
                R.anim.nexus_page_exit,
                R.anim.nexus_page_pop_enter,
                R.anim.nexus_page_pop_exit
            )
            replace(R.id.list_detail_container, pageFragment(page))
            if (addToHistory) addToBackStack("nexus_page_$page")
        }
        currentPage = page
        selectedTunnel = null
        updateNavigation()
    }

    private fun updateNavigation() {
        val items = listOf(
            R.id.nexus_nav_home to PAGE_HOME,
            R.id.nexus_nav_connection to PAGE_CONNECTION,
            R.id.nexus_nav_notifications to PAGE_NOTIFICATIONS
        )
        items.forEach { (id, page) ->
            findViewById<TextView>(id)?.apply {
                setTextColor(if (currentPage == page) 0xFF3FA9F5.toInt() else 0xFF9AA8C2.toInt())
                alpha = if (currentPage == page) 1f else 0.82f
            }
        }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        outState.putInt(STATE_PAGE, currentPage)
        super.onSaveInstanceState(outState)
    }

    override fun dispatchTouchEvent(event: MotionEvent): Boolean {
        if (!isTwoPaneLayout && supportFragmentManager.backStackEntryCount == 0) {
            when (event.actionMasked) {
                MotionEvent.ACTION_DOWN -> {
                    swipeStartX = event.x
                    swipeStartY = event.y
                }
                MotionEvent.ACTION_UP -> {
                    val dx = event.x - swipeStartX
                    val dy = event.y - swipeStartY
                    if (kotlin.math.abs(dx) > 100f &&
                        kotlin.math.abs(dx) > kotlin.math.abs(dy) * 1.4f
                    ) {
                        val next = when {
                            dx < 0 && currentPage < PAGE_NOTIFICATIONS -> currentPage + 1
                            dx > 0 && currentPage > PAGE_HOME -> currentPage - 1
                            else -> currentPage
                        }
                        if (next != currentPage) {
                            showPage(next)
                            return true
                        }
                    }
                }
            }
        }
        return super.dispatchTouchEvent(event)
    }

    override fun onCreateOptionsMenu(menu: Menu): Boolean {
        menuInflater.inflate(R.menu.main_activity, menu)
        return true
    }

    override fun onOptionsItemSelected(item: MenuItem): Boolean = when (item.itemId) {
        android.R.id.home -> {
            onBackPressedDispatcher.onBackPressed()
            true
        }
        R.id.menu_action_edit -> {
            supportFragmentManager.commit {
                replace(if (isTwoPaneLayout) R.id.detail_container else R.id.list_detail_container, TunnelEditorFragment())
                setTransition(FragmentTransaction.TRANSIT_FRAGMENT_FADE)
                addToBackStack(null)
            }
            true
        }
        R.id.menu_action_save -> false
        R.id.menu_settings -> {
            startActivity(Intent(this, SettingsActivity::class.java))
            true
        }
        else -> super.onOptionsItemSelected(item)
    }

    override fun onSelectedTunnelChanged(oldTunnel: ObservableTunnel?, newTunnel: ObservableTunnel?): Boolean {
        val manager = supportFragmentManager
        if (manager.isStateSaved) return false
        val count = manager.backStackEntryCount
        if (newTunnel == null) {
            manager.popBackStackImmediate(0, FragmentManager.POP_BACK_STACK_INCLUSIVE)
            return true
        }
        if (count == 2) {
            manager.popBackStackImmediate()
        } else if (count == 0 && currentPage == PAGE_HOME) {
            manager.commit {
                add(if (isTwoPaneLayout) R.id.detail_container else R.id.list_detail_container, TunnelDetailFragment())
                setTransition(FragmentTransaction.TRANSIT_FRAGMENT_FADE)
                addToBackStack(null)
            }
        }
        return true
    }

    companion object {
        private const val PAGE_HOME = 0
        private const val PAGE_CONNECTION = 1
        private const val PAGE_NOTIFICATIONS = 2
        private const val STATE_PAGE = "nexus_current_page"
    }
}
