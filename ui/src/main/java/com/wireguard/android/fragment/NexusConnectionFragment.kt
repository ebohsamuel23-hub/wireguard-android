/*
 * Copyright © 2017-2025 WireGuard LLC. All Rights Reserved.
 * SPDX-License-Identifier: Apache-2.0
 */
package com.wireguard.android.fragment

import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.TextView
import androidx.lifecycle.lifecycleScope
import com.wireguard.android.Application
import com.wireguard.android.R
import com.wireguard.android.backend.Tunnel
import com.wireguard.android.model.ObservableTunnel
import com.wireguard.android.util.QuantityFormatter
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/** Dedicated connection page backed by the real WireGuard tunnel state and counters. */
class NexusConnectionFragment : BaseFragment() {
    private var statusJob: Job? = null
    private var stateText: TextView? = null
    private var hintText: TextView? = null
    private var rxText: TextView? = null
    private var txText: TextView? = null
    private var handshakeText: TextView? = null

    override fun onCreateView(inflater: LayoutInflater, container: ViewGroup?, savedInstanceState: Bundle?): View =
        inflater.inflate(R.layout.nexus_connection_page, container, false)

    override fun onViewCreated(view: View, savedInstanceState: Bundle?) {
        super.onViewCreated(view, savedInstanceState)
        stateText = view.findViewById(R.id.nexus_connection_state)
        hintText = view.findViewById(R.id.nexus_connection_hint)
        rxText = view.findViewById(R.id.nexus_connection_rx)
        txText = view.findViewById(R.id.nexus_connection_tx)
        handshakeText = view.findViewById(R.id.nexus_connection_handshake)
    }

    override fun onSelectedTunnelChanged(oldTunnel: ObservableTunnel?, newTunnel: ObservableTunnel?) {
        // The polling loop reads the manager's current tunnel state.
    }

    override fun onResume() {
        super.onResume()
        statusJob?.cancel()
        statusJob = viewLifecycleOwner.lifecycleScope.launch {
            while (isResumed) {
                refreshConnectionStatus()
                delay(1000)
            }
        }
    }

    override fun onPause() {
        statusJob?.cancel()
        statusJob = null
        super.onPause()
    }

    override fun onDestroyView() {
        stateText = null
        hintText = null
        rxText = null
        txText = null
        handshakeText = null
        super.onDestroyView()
    }

    private suspend fun refreshConnectionStatus() {
        val state = stateText ?: return
        try {
            val tunnel = Application.getTunnelManager().getTunnels()
                .firstOrNull { it.state == Tunnel.State.UP }
            if (tunnel == null) {
                state.text = "Déconnecté"
                hintText?.text = "Aucun tunnel WireGuard n’est actuellement actif."
                rxText?.text = "—"
                txText?.text = "—"
                handshakeText?.text = "Aucune session active"
                return
            }
            state.text = "Connecté"
            hintText?.text = "Tunnel actif : ${tunnel.name}"
            val stats = tunnel.getStatisticsAsync()
            rxText?.text = QuantityFormatter.formatBytes(stats.totalRx())
            txText?.text = QuantityFormatter.formatBytes(stats.totalTx())
            handshakeText?.text = "Statistiques WireGuard actualisées"
        } catch (_: Throwable) {
            state.text = "État indisponible"
            hintText?.text = "Impossible de lire l’état du tunnel pour le moment."
            rxText?.text = "—"
            txText?.text = "—"
            handshakeText?.text = "Données temporairement indisponibles"
        }
    }
}
