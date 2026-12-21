/*
 * Copyright © 2017-2025 WireGuard LLC. All Rights Reserved.
 * SPDX-License-Identifier: Apache-2.0
 */
package com.wireguard.android.fragment

import android.os.Bundle
import android.view.LayoutInflater
import android.view.Menu
import android.view.MenuInflater
import android.view.MenuItem
import android.view.View
import android.view.ViewGroup
import androidx.core.view.MenuProvider
import androidx.databinding.DataBindingUtil
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.lifecycleScope
import com.wireguard.android.R
import com.wireguard.android.backend.Tunnel
import com.wireguard.android.databinding.TunnelDetailFragmentBinding
import com.wireguard.android.databinding.TunnelDetailPeerBinding
import com.wireguard.android.model.ObservableTunnel
import com.wireguard.android.util.QuantityFormatter
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch

/**
 * Fragment that shows details about a specific tunnel and its live connection status.
 */
class TunnelDetailFragment : BaseFragment(), MenuProvider {
    private var binding: TunnelDetailFragmentBinding? = null
    private var statsJob: Job? = null

    override fun onMenuItemSelected(menuItem: MenuItem): Boolean = false

    override fun onCreateMenu(menu: Menu, menuInflater: MenuInflater) {
        menuInflater.inflate(R.menu.tunnel_detail, menu)
    }

    override fun onCreateView(
        inflater: LayoutInflater, container: ViewGroup?,
        savedInstanceState: Bundle?
    ): View? {
        super.onCreateView(inflater, container, savedInstanceState)
        binding = TunnelDetailFragmentBinding.inflate(inflater, container, false)
        binding?.executePendingBindings()
        return binding?.root
    }

    override fun onViewCreated(view: View, savedInstanceState: Bundle?) {
        super.onViewCreated(view, savedInstanceState)
        requireActivity().addMenuProvider(this, viewLifecycleOwner, Lifecycle.State.RESUMED)
    }

    override fun onDestroyView() {
        statsJob?.cancel()
        statsJob = null
        binding = null
        super.onDestroyView()
    }

    override fun onResume() {
        super.onResume()
        statsJob?.cancel()
        statsJob = lifecycleScope.launch {
            while (isActive) {
                updateStats()
                delay(1000)
            }
        }
    }

    override fun onSelectedTunnelChanged(oldTunnel: ObservableTunnel?, newTunnel: ObservableTunnel?) {
        val currentBinding = binding ?: return
        currentBinding.tunnel = newTunnel
        if (newTunnel == null) {
            currentBinding.config = null
        } else {
            lifecycleScope.launch {
                try {
                    val config = newTunnel.getConfigAsync()
                    if (binding === currentBinding) currentBinding.config = config
                } catch (e: CancellationException) {
                    throw e
                } catch (_: Exception) {
                    if (binding === currentBinding) currentBinding.config = null
                }
            }
        }
        lifecycleScope.launch { updateStats() }
    }

    override fun onStop() {
        statsJob?.cancel()
        statsJob = null
        super.onStop()
    }

    override fun onViewStateRestored(savedInstanceState: Bundle?) {
        binding ?: return
        binding!!.fragment = this
        onSelectedTunnelChanged(null, selectedTunnel)
        super.onViewStateRestored(savedInstanceState)
    }

    private suspend fun updateStats() {
        val currentBinding = binding ?: return
        val tunnel = currentBinding.tunnel
        if (!isResumed) return

        when (tunnel?.state) {
            Tunnel.State.UP -> currentBinding.connectionStateText.text = "Connecté · tunnel WireGuard actif"
            Tunnel.State.TOGGLE -> currentBinding.connectionStateText.text = "Changement d'état en cours…"
            Tunnel.State.DOWN -> currentBinding.connectionStateText.text = "Déconnecté"
            null -> currentBinding.connectionStateText.text = "Aucun tunnel sélectionné"
        }

        if (tunnel == null || tunnel.state != Tunnel.State.UP) {
            currentBinding.connectionRxText.text = "—"
            currentBinding.connectionTxText.text = "—"
            currentBinding.connectionHandshakeText.text = "Aucun handshake disponible"
            clearPeerStats(currentBinding)
            return
        }

        try {
            val statistics = tunnel.getStatisticsAsync()
            if (binding !== currentBinding || !isResumed) return

            currentBinding.connectionRxText.text = QuantityFormatter.formatBytes(statistics.totalRx())
            currentBinding.connectionTxText.text = QuantityFormatter.formatBytes(statistics.totalTx())

            val latestHandshake = statistics.peers()
                .mapNotNull { statistics.peer(it)?.latestHandshakeEpochMillis }
                .filter { it > 0L }
                .maxOrNull() ?: 0L
            currentBinding.connectionHandshakeText.text =
                if (latestHandshake > 0L) QuantityFormatter.formatEpochAgo(latestHandshake)
                else "En attente du premier handshake"

            for (i in 0 until currentBinding.peersLayout.childCount) {
                val peer: TunnelDetailPeerBinding =
                    DataBindingUtil.getBinding(currentBinding.peersLayout.getChildAt(i)) ?: continue
                val publicKey = peer.item?.publicKey ?: continue
                val peerStats = statistics.peer(publicKey)
                if (peerStats == null || (peerStats.rxBytes == 0L && peerStats.txBytes == 0L)) {
                    peer.transferLabel.visibility = View.GONE
                    peer.transferText.visibility = View.GONE
                } else {
                    peer.transferText.text = getString(
                        R.string.transfer_rx_tx,
                        QuantityFormatter.formatBytes(peerStats.rxBytes),
                        QuantityFormatter.formatBytes(peerStats.txBytes)
                    )
                    peer.transferLabel.visibility = View.VISIBLE
                    peer.transferText.visibility = View.VISIBLE
                }
                if (peerStats == null || peerStats.latestHandshakeEpochMillis == 0L) {
                    peer.latestHandshakeLabel.visibility = View.GONE
                    peer.latestHandshakeText.visibility = View.GONE
                } else {
                    peer.latestHandshakeText.text =
                        QuantityFormatter.formatEpochAgo(peerStats.latestHandshakeEpochMillis)
                    peer.latestHandshakeLabel.visibility = View.VISIBLE
                    peer.latestHandshakeText.visibility = View.VISIBLE
                }
            }
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            if (binding !== currentBinding) return
            currentBinding.connectionRxText.text = "Indisponible"
            currentBinding.connectionTxText.text = "Indisponible"
            currentBinding.connectionHandshakeText.text = "Statistiques temporairement indisponibles"
            clearPeerStats(currentBinding)
        }
    }

    private fun clearPeerStats(currentBinding: TunnelDetailFragmentBinding) {
        for (i in 0 until currentBinding.peersLayout.childCount) {
            val peer: TunnelDetailPeerBinding =
                DataBindingUtil.getBinding(currentBinding.peersLayout.getChildAt(i)) ?: continue
            peer.transferLabel.visibility = View.GONE
            peer.transferText.visibility = View.GONE
            peer.latestHandshakeLabel.visibility = View.GONE
            peer.latestHandshakeText.visibility = View.GONE
        }
    }
}
