/*
 * Copyright © 2017-2025 WireGuard LLC. All Rights Reserved.
 * SPDX-License-Identifier: Apache-2.0
 */
package com.wireguard.android.fragment

import android.content.Intent
import android.content.res.Resources
import android.graphics.Color
import android.os.Bundle
import android.util.Log
import android.view.LayoutInflater
import android.view.MotionEvent
import android.view.Menu
import android.view.MenuItem
import android.view.View
import android.view.ViewGroup
import android.view.animation.Animation
import android.view.animation.AnimationUtils
import android.view.animation.DecelerateInterpolator
import android.widget.Toast
import androidx.activity.OnBackPressedCallback
import androidx.activity.addCallback
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.appcompat.view.ActionMode
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.repeatOnLifecycle
import com.google.android.material.snackbar.Snackbar
import com.google.zxing.qrcode.QRCodeReader
import com.journeyapps.barcodescanner.ScanContract
import com.journeyapps.barcodescanner.ScanOptions
import com.wireguard.android.Application
import com.wireguard.android.R
import com.wireguard.android.activity.TunnelCreatorActivity
import com.wireguard.android.databinding.ObservableKeyedRecyclerViewAdapter.RowConfigurationHandler
import com.wireguard.android.databinding.TunnelListFragmentBinding
import com.wireguard.android.databinding.TunnelListItemBinding
import com.wireguard.android.model.ObservableTunnel
import com.wireguard.android.updater.SnackbarUpdateShower
import com.wireguard.android.util.ErrorMessages
import com.wireguard.android.util.QrCodeFromFileScanner
import com.wireguard.android.util.TunnelImporter
import com.wireguard.android.widget.MultiselectableRelativeLayout
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import java.text.DateFormat
import java.util.Date
import kotlin.math.abs

/**
 * Fragment containing a list of known WireGuard tunnels. It allows creating and deleting tunnels.
 */
class TunnelListFragment : BaseFragment() {
    private val actionModeListener = ActionModeListener()
    private var actionMode: ActionMode? = null
    private var backPressedCallback: OnBackPressedCallback? = null
    private var binding: TunnelListFragmentBinding? = null
    private val tunnelFileImportResultLauncher = registerForActivityResult(ActivityResultContracts.GetContent()) { data ->
        if (data == null) return@registerForActivityResult
        val activity = activity ?: return@registerForActivityResult
        val contentResolver = activity.contentResolver ?: return@registerForActivityResult
        activity.lifecycleScope.launch {
            if (QrCodeFromFileScanner.validContentType(contentResolver, data)) {
                try {
                    val qrCodeFromFileScanner = QrCodeFromFileScanner(contentResolver, QRCodeReader())
                    val result = qrCodeFromFileScanner.scan(data)
                    TunnelImporter.importTunnel(parentFragmentManager, result.text) { showSnackbar(it) }
                } catch (e: Exception) {
                    val error = ErrorMessages[e]
                    val message = Application.get().resources.getString(R.string.import_error, error)
                    Log.e(TAG, message, e)
                    showSnackbar(message)
                }
            } else {
                TunnelImporter.importTunnel(contentResolver, data) { showSnackbar(it) }
            }
        }
    }

    private val qrImportResultLauncher = registerForActivityResult(ScanContract()) { result ->
        val qrCode = result.contents
        val activity = activity
        if (qrCode != null && activity != null) {
            activity.lifecycleScope.launch { TunnelImporter.importTunnel(parentFragmentManager, qrCode) { showSnackbar(it) } }
        }
    }

    private val snackbarUpdateShower = SnackbarUpdateShower(this)
    private var swipeStartX = 0f
    private var swipeStartY = 0f

    override fun onViewCreated(view: View, savedInstanceState: Bundle?) {
        super.onViewCreated(view, savedInstanceState)
        if (savedInstanceState != null) {
            val checkedItems = savedInstanceState.getIntegerArrayList(CHECKED_ITEMS)
            if (checkedItems != null) {
                for (i in checkedItems) actionModeListener.setItemChecked(i, true)
            }
        }
        viewLifecycleOwner.lifecycleScope.launch {
            viewLifecycleOwner.repeatOnLifecycle(Lifecycle.State.STARTED) {
                while (isActive) {
                    refreshNexusConnectionStatus()
                    delay(1500)
                }
            }
        }
    }

    override fun onCreateView(
        inflater: LayoutInflater, container: ViewGroup?,
        savedInstanceState: Bundle?
    ): View? {
        super.onCreateView(inflater, container, savedInstanceState)
        binding = TunnelListFragmentBinding.inflate(inflater, container, false)
        val bottomSheet = AddTunnelsSheet()
        binding?.apply {
            createFab.setOnClickListener {
                if (childFragmentManager.findFragmentByTag("BOTTOM_SHEET") != null)
                    return@setOnClickListener
                childFragmentManager.setFragmentResultListener(AddTunnelsSheet.REQUEST_KEY_NEW_TUNNEL, viewLifecycleOwner) { _, bundle ->
                    when (bundle.getString(AddTunnelsSheet.REQUEST_METHOD)) {
                        AddTunnelsSheet.REQUEST_CREATE -> {
                            startActivity(Intent(requireActivity(), TunnelCreatorActivity::class.java))
                        }

                        AddTunnelsSheet.REQUEST_IMPORT -> {
                            tunnelFileImportResultLauncher.launch("*/*")
                        }

                        AddTunnelsSheet.REQUEST_SCAN -> {
                            qrImportResultLauncher.launch(
                                ScanOptions()
                                    .setOrientationLocked(false)
                                    .setBeepEnabled(false)
                                    .setPrompt(getString(R.string.qr_code_hint))
                            )
                        }
                    }
                }
                bottomSheet.showNow(childFragmentManager, "BOTTOM_SHEET")
            }
            executePendingBindings()
            snackbarUpdateShower.attach(mainContainer, createFab)
            setupNexusPlans(root, this@TunnelListFragment)
            installNexusSwipeHandlers(root)
        }
        backPressedCallback = requireActivity().onBackPressedDispatcher.addCallback(this) { actionMode?.finish() }
        backPressedCallback?.isEnabled = false

        return binding?.root
    }

    private fun installNexusSwipeHandlers(view: View) {
        view.setOnTouchListener { _, event ->
            when (event.actionMasked) {
                MotionEvent.ACTION_DOWN -> {
                    swipeStartX = event.x
                    swipeStartY = event.y
                }
                MotionEvent.ACTION_UP -> {
                    val dx = event.x - swipeStartX
                    val dy = event.y - swipeStartY
                    val threshold = (24f * resources.displayMetrics.density).coerceAtLeast(72f)
                    if (abs(dx) > threshold && abs(dx) > abs(dy) * 1.35f) {
                        val currentBinding = binding
                        if (currentBinding != null) {
                            if (dx < 0f && currentBinding.nexusMainPage.visibility == View.VISIBLE) {
                                switchNexusPage(page = 1)
                            } else if (dx < 0f && currentBinding.nexusStatusPage.visibility == View.VISIBLE) {
                                switchNexusPage(page = 2)
                            } else if (dx > 0f && currentBinding.nexusNotificationsPage.visibility == View.VISIBLE) {
                                switchNexusPage(page = 1)
                            } else if (dx > 0f && currentBinding.nexusStatusPage.visibility == View.VISIBLE) {
                                switchNexusPage(page = 0)
                            }
                        }
                    }
                }
            }
            false
        }
        if (view is ViewGroup) {
            for (index in 0 until view.childCount) installNexusSwipeHandlers(view.getChildAt(index))
        }
    }

    private fun switchNexusPage(page: Int) {
        val currentBinding = binding ?: return
        val pages = listOf(
            currentBinding.nexusMainPage,
            currentBinding.nexusStatusPage,
            currentBinding.nexusNotificationsPage
        )
        if (page !in pages.indices) return
        val incoming = pages[page]
        if (incoming.visibility == View.VISIBLE) return
        val outgoing = pages.firstOrNull { it.visibility == View.VISIBLE } ?: pages[0]

        val width = currentBinding.root.width.toFloat().coerceAtLeast(1f)
        val direction = if (page > pages.indexOf(outgoing)) 1f else -1f
        incoming.animate().cancel()
        outgoing.animate().cancel()
        incoming.visibility = View.VISIBLE
        incoming.translationX = width * 0.16f * direction
        incoming.alpha = 0f
        incoming.animate()
            .translationX(0f)
            .alpha(1f)
            .setDuration(260L)
            .setInterpolator(DecelerateInterpolator())
            .start()
        outgoing.animate()
            .translationX(-width * 0.10f * direction)
            .alpha(0f)
            .setDuration(220L)
            .setInterpolator(DecelerateInterpolator())
            .withEndAction {
                outgoing.visibility = View.GONE
                outgoing.translationX = 0f
                outgoing.alpha = 1f
            }
            .start()

        if (page == 1) viewLifecycleOwner.lifecycleScope.launch { refreshNexusConnectionStatus() }
        if (page == 2) refreshNexusNotifications()
    }

    private fun refreshNexusNotifications() {
        val currentBinding = binding ?: return
        val context = context ?: return
        val container = currentBinding.nexusNotificationsList
        container.removeAllViews()
        val preferences = context.getSharedPreferences("nexus_notifications", android.content.Context.MODE_PRIVATE)
        val stored = preferences.getString("items", null)
        val notifications = try {
            if (stored.isNullOrBlank()) org.json.JSONArray() else org.json.JSONArray(stored)
        } catch (_: Exception) {
            org.json.JSONArray()
        }

        if (notifications.length() == 0) {
            val empty = android.widget.TextView(context).apply {
                setBackgroundResource(R.drawable.nexus_row_bg)
                setPadding(
                    (18 * resources.displayMetrics.density).toInt(),
                    (22 * resources.displayMetrics.density).toInt(),
                    (18 * resources.displayMetrics.density).toInt(),
                    (22 * resources.displayMetrics.density).toInt()
                )
                setTextColor(Color.rgb(196, 210, 232))
                textSize = 14f
                gravity = android.view.Gravity.CENTER
                text = "Aucune notification pour le moment.\n\nLes notifications d’achat et d’activation apparaîtront ici."
            }
            container.addView(empty, ViewGroup.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
            ))
            return
        }

        for (index in notifications.length() - 1 downTo 0) {
            val item = notifications.optJSONObject(index) ?: continue
            val title = item.optString("title", "Notification NEXUS")
            val message = item.optString("message", "")
            val time = item.optLong("time", 0L)
            val card = android.widget.LinearLayout(context).apply {
                orientation = android.widget.LinearLayout.VERTICAL
                setBackgroundResource(R.drawable.nexus_row_bg)
                setPadding(
                    (16 * resources.displayMetrics.density).toInt(),
                    (14 * resources.displayMetrics.density).toInt(),
                    (16 * resources.displayMetrics.density).toInt(),
                    (14 * resources.displayMetrics.density).toInt()
                )
            }
            card.addView(android.widget.TextView(context).apply {
                text = title
                setTextColor(Color.WHITE)
                textSize = 16f
                setTypeface(typeface, android.graphics.Typeface.BOLD)
            })
            card.addView(android.widget.TextView(context).apply {
                text = message
                setTextColor(Color.rgb(196, 210, 232))
                textSize = 14f
                setPadding(0, (6 * resources.displayMetrics.density).toInt(), 0, 0)
            })
            if (time > 0L) {
                card.addView(android.widget.TextView(context).apply {
                    text = DateFormat.getDateTimeInstance(DateFormat.SHORT, DateFormat.SHORT).format(Date(time))
                    setTextColor(Color.rgb(143, 168, 201))
                    textSize = 11f
                    setPadding(0, (8 * resources.displayMetrics.density).toInt(), 0, 0)
                })
            }
            val params = ViewGroup.MarginLayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
            ).apply { bottomMargin = (10 * resources.displayMetrics.density).toInt() }
            container.addView(card, params)
        }
    }

    private suspend fun refreshNexusConnectionStatus() {
        val currentBinding = binding ?: return
        try {
            val tunnels = Application.getTunnelManager().getTunnels()
            val active = tunnels.firstOrNull { it.state == com.wireguard.android.backend.Tunnel.State.UP }
            val selected = active ?: selectedTunnel ?: tunnels.firstOrNull()
            val connected = active != null

            currentBinding.nexusMainConnectionStatus.text =
                if (connected) "● VPN connecté" else "● VPN déconnecté"
            currentBinding.nexusMainConnectionStatus.setTextColor(
                if (connected) Color.rgb(73, 210, 166) else Color.rgb(166, 181, 202)
            )

            if (selected == null) {
                currentBinding.nexusConnectionState.text = "Déconnecté"
                currentBinding.nexusConnectionDetail.text = "Aucun tunnel disponible. Ajoute un serveur pour commencer."
                currentBinding.nexusConnectionTunnel.text = "Serveur : aucun"
                currentBinding.nexusConnectionTransfer.text = "Trafic reçu : —\nTrafic envoyé : —"
                currentBinding.nexusConnectionHandshake.text = "Dernier échange : —"
                currentBinding.nexusConnectionPeers.text = "Pairs WireGuard : 0"
                currentBinding.nexusConnectionPeerDetails.removeAllViews()
                return
            }

            currentBinding.nexusConnectionState.text = if (connected) "Connecté" else "Déconnecté"
            currentBinding.nexusConnectionDetail.text = if (connected)
                "Le tunnel WireGuard est actif et protège le trafic configuré."
            else
                "Le tunnel est configuré, mais aucune connexion WireGuard n'est active."
            currentBinding.nexusConnectionTunnel.text = "Serveur : ${selected.name}"

            if (currentBinding.nexusStatusPage.visibility == View.VISIBLE && connected) {
                val stats = selected.getStatisticsAsync()
                currentBinding.nexusConnectionTransfer.text =
                    "Trafic reçu : ${android.text.format.Formatter.formatShortFileSize(requireContext(), stats.totalRx())}\n" +
                    "Trafic envoyé : ${android.text.format.Formatter.formatShortFileSize(requireContext(), stats.totalTx())}"

                val latestHandshake = stats.peers()
                    .mapNotNull { stats.peer(it)?.latestHandshakeEpochMillis() }
                    .filter { it > 0L }
                    .maxOrNull()
                val peerKeys = stats.peers()
                currentBinding.nexusConnectionPeers.text = "Pairs WireGuard : ${peerKeys.size}"
                val peerDetails = currentBinding.nexusConnectionPeerDetails
                peerDetails.removeAllViews()
                peerKeys.forEachIndexed { index, peerKey ->
                    val peerStats = stats.peer(peerKey) ?: return@forEachIndexed
                    val peerHandshake = peerStats.latestHandshakeEpochMillis()
                    val handshakeLabel = if (peerHandshake > 0L)
                        DateFormat.getDateTimeInstance(DateFormat.SHORT, DateFormat.MEDIUM).format(Date(peerHandshake))
                    else
                        "En attente"
                    val peerView = android.widget.TextView(requireContext()).apply {
                        setBackgroundResource(R.drawable.nexus_row_bg)
                        setPadding(
                            (16 * resources.displayMetrics.density).toInt(),
                            (14 * resources.displayMetrics.density).toInt(),
                            (16 * resources.displayMetrics.density).toInt(),
                            (14 * resources.displayMetrics.density).toInt()
                        )
                        setTextColor(Color.WHITE)
                        textSize = 13f
                        text = "Pair ${index + 1} · ${peerKey.toBase64().take(12)}…\n" +
                            "Reçu : ${android.text.format.Formatter.formatShortFileSize(requireContext(), peerStats.rxBytes())} · " +
                            "Envoyé : ${android.text.format.Formatter.formatShortFileSize(requireContext(), peerStats.txBytes())}\n" +
                            "Dernier échange : $handshakeLabel"
                    }
                    peerView.layoutParams = ViewGroup.LayoutParams(
                        ViewGroup.LayoutParams.MATCH_PARENT,
                        ViewGroup.LayoutParams.WRAP_CONTENT
                    )
                    peerDetails.addView(peerView)
                }
                currentBinding.nexusConnectionHandshake.text = if (latestHandshake == null)
                    "Dernier échange : en attente"
                else
                    "Dernier échange : ${DateFormat.getDateTimeInstance(DateFormat.SHORT, DateFormat.MEDIUM).format(Date(latestHandshake))}"
            } else {
                currentBinding.nexusConnectionTransfer.text = "Trafic reçu : —\nTrafic envoyé : —"
                currentBinding.nexusConnectionHandshake.text = "Dernier échange : —"
                currentBinding.nexusConnectionPeers.text = "Pairs WireGuard : —"
                currentBinding.nexusConnectionPeerDetails.removeAllViews()
            }
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e
        } catch (e: Exception) {
            Log.e(TAG, "Unable to refresh Nexus connection status", e)
            currentBinding.nexusConnectionDetail.text = "Impossible de récupérer les informations du tunnel."
        }
    }

    override fun onDestroyView() {
        binding = null
        super.onDestroyView()
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        outState.putIntegerArrayList(CHECKED_ITEMS, actionModeListener.getCheckedItems())
    }

    override fun onSelectedTunnelChanged(oldTunnel: ObservableTunnel?, newTunnel: ObservableTunnel?) {
        binding ?: return
        lifecycleScope.launch {
            val tunnels = Application.getTunnelManager().getTunnels()
            if (newTunnel != null) viewForTunnel(newTunnel, tunnels)?.setSingleSelected(true)
            if (oldTunnel != null) viewForTunnel(oldTunnel, tunnels)?.setSingleSelected(false)
        }
    }

    private fun onTunnelDeletionFinished(count: Int, throwable: Throwable?) {
        val message: String
        val ctx = activity ?: Application.get()
        if (throwable == null) {
            message = ctx.resources.getQuantityString(R.plurals.delete_success, count, count)
        } else {
            val error = ErrorMessages[throwable]
            message = ctx.resources.getQuantityString(R.plurals.delete_error, count, count, error)
            Log.e(TAG, message, throwable)
        }
        showSnackbar(message)
    }

    override fun onViewStateRestored(savedInstanceState: Bundle?) {
        super.onViewStateRestored(savedInstanceState)
        binding ?: return
        binding!!.fragment = this
        lifecycleScope.launch { binding!!.tunnels = Application.getTunnelManager().getTunnels() }
        binding!!.rowConfigurationHandler = object : RowConfigurationHandler<TunnelListItemBinding, ObservableTunnel> {
            override fun onConfigureRow(binding: TunnelListItemBinding, item: ObservableTunnel, position: Int) {
                binding.fragment = this@TunnelListFragment
                binding.root.setOnClickListener {
                    if (actionMode == null) {
                        selectedTunnel = item
                    } else {
                        actionModeListener.toggleItemChecked(position)
                    }
                }
                binding.root.setOnLongClickListener {
                    actionModeListener.toggleItemChecked(position)
                    true
                }
                if (actionMode != null)
                    (binding.root as MultiselectableRelativeLayout).setMultiSelected(actionModeListener.checkedItems.contains(position))
                else
                    (binding.root as MultiselectableRelativeLayout).setSingleSelected(selectedTunnel == item)
            }
        }
    }

    private fun showSnackbar(message: CharSequence) {
        val binding = binding
        if (binding != null)
            Snackbar.make(binding.mainContainer, message, Snackbar.LENGTH_LONG)
                .setAnchorView(binding.createFab)
                .show()
        else
            Toast.makeText(activity ?: Application.get(), message, Toast.LENGTH_SHORT).show()
    }

    private fun viewForTunnel(tunnel: ObservableTunnel, tunnels: List<*>): MultiselectableRelativeLayout? {
        return binding?.tunnelList?.findViewHolderForAdapterPosition(tunnels.indexOf(tunnel))?.itemView as? MultiselectableRelativeLayout
    }

    private inner class ActionModeListener : ActionMode.Callback {
        val checkedItems: MutableCollection<Int> = HashSet()
        private var resources: Resources? = null

        fun getCheckedItems(): ArrayList<Int> {
            return ArrayList(checkedItems)
        }

        override fun onActionItemClicked(mode: ActionMode, item: MenuItem): Boolean {
            return when (item.itemId) {
                R.id.menu_action_delete -> {
                    val activity = activity ?: return true
                    val copyCheckedItems = HashSet(checkedItems)
                    binding?.createFab?.apply {
                        visibility = View.VISIBLE
                        scaleX = 1f
                        scaleY = 1f
                    }
                    activity.lifecycleScope.launch {
                        try {
                            val tunnels = Application.getTunnelManager().getTunnels()
                            val tunnelsToDelete = ArrayList<ObservableTunnel>()
                            for (position in copyCheckedItems) tunnelsToDelete.add(tunnels[position])
                            val futures = tunnelsToDelete.map { async(SupervisorJob()) { it.deleteAsync() } }
                            onTunnelDeletionFinished(futures.awaitAll().size, null)
                        } catch (e: Throwable) {
                            onTunnelDeletionFinished(0, e)
                        }
                    }
                    checkedItems.clear()
                    mode.finish()
                    true
                }

                R.id.menu_action_select_all -> {
                    lifecycleScope.launch {
                        val tunnels = Application.getTunnelManager().getTunnels()
                        for (i in 0 until tunnels.size) {
                            setItemChecked(i, true)
                        }
                    }
                    true
                }

                else -> false
            }
        }

        override fun onCreateActionMode(mode: ActionMode, menu: Menu): Boolean {
            actionMode = mode
            backPressedCallback?.isEnabled = true
            if (activity != null) {
                resources = activity!!.resources
            }
            animateFab(binding?.createFab, false)
            mode.menuInflater.inflate(R.menu.tunnel_list_action_mode, menu)
            binding?.tunnelList?.adapter?.notifyDataSetChanged()
            return true
        }

        override fun onDestroyActionMode(mode: ActionMode) {
            actionMode = null
            backPressedCallback?.isEnabled = false
            resources = null
            animateFab(binding?.createFab, true)
            checkedItems.clear()
            binding?.tunnelList?.adapter?.notifyDataSetChanged()
        }

        override fun onPrepareActionMode(mode: ActionMode, menu: Menu): Boolean {
            updateTitle(mode)
            return false
        }

        fun setItemChecked(position: Int, checked: Boolean) {
            if (checked) {
                checkedItems.add(position)
            } else {
                checkedItems.remove(position)
            }
            val adapter = if (binding == null) null else binding!!.tunnelList.adapter
            if (actionMode == null && !checkedItems.isEmpty() && activity != null) {
                (activity as AppCompatActivity).startSupportActionMode(this)
            } else if (actionMode != null && checkedItems.isEmpty()) {
                actionMode!!.finish()
            }
            adapter?.notifyItemChanged(position)
            updateTitle(actionMode)
        }

        fun toggleItemChecked(position: Int) {
            setItemChecked(position, !checkedItems.contains(position))
        }

        private fun updateTitle(mode: ActionMode?) {
            if (mode == null) {
                return
            }
            val count = checkedItems.size
            if (count == 0) {
                mode.title = ""
            } else {
                mode.title = resources!!.getQuantityString(R.plurals.delete_title, count, count)
            }
        }

        private fun animateFab(view: View?, show: Boolean) {
            view ?: return
            val animation = AnimationUtils.loadAnimation(
                context, if (show) R.anim.scale_up else R.anim.scale_down
            )
            animation.setAnimationListener(object : Animation.AnimationListener {
                override fun onAnimationRepeat(animation: Animation?) {
                }

                override fun onAnimationEnd(animation: Animation?) {
                    if (!show) view.visibility = View.GONE
                }

                override fun onAnimationStart(animation: Animation?) {
                    if (show) view.visibility = View.VISIBLE
                }
            })
            view.startAnimation(animation)
        }
    }

    companion object {
        private const val CHECKED_ITEMS = "CHECKED_ITEMS"
        private const val TAG = "WireGuard/TunnelListFragment"
    }
}
