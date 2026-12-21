/*
 * Copyright © 2017-2025 WireGuard LLC. All Rights Reserved.
 * SPDX-License-Identifier: Apache-2.0
 */
package com.wireguard.android.fragment

import android.graphics.Color
import android.os.Bundle
import android.view.Gravity
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import androidx.lifecycle.lifecycleScope
import com.wireguard.android.Application
import com.wireguard.android.backend.Tunnel
import com.wireguard.android.model.ObservableTunnel
import com.wireguard.android.util.QuantityFormatter
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/** Dedicated live connection-status page for Nexus. */
class NexusConnectionFragment : BaseFragment() {
    private var statusJob: Job? = null
    private var statusText: TextView? = null
    private var tunnelText: TextView? = null
    private var transferText: TextView? = null

    override fun onCreateView(
        inflater: LayoutInflater,
        container: ViewGroup?,
        savedInstanceState: Bundle?
    ): View {
        val density = resources.displayMetrics.density
        fun dp(value: Int) = (value * density).toInt()
        val root = ScrollView(requireContext()).apply {
            setBackgroundColor(Color.rgb(15, 18, 28))
            isFillViewport = true
        }
        val content = LinearLayout(requireContext()).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(24), dp(28), dp(24), dp(24))
        }
        root.addView(content, ViewGroup.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT,
            ViewGroup.LayoutParams.WRAP_CONTENT
        ))

        content.addView(TextView(requireContext()).apply {
            text = "ÉTAT DE CONNEXION"
            textSize = 13f
            setTextColor(Color.rgb(142, 92, 247))
            letterSpacing = 0.08f
        })
        statusText = TextView(requireContext()).apply {
            text = "Vérification…"
            textSize = 28f
            setTextColor(Color.WHITE)
            setPadding(0, dp(16), 0, dp(8))
        }
        content.addView(statusText)
        tunnelText = TextView(requireContext()).apply {
            text = "Recherche d’un tunnel WireGuard actif."
            textSize = 16f
            setTextColor(Color.LTGRAY)
        }
        content.addView(tunnelText)
        transferText = TextView(requireContext()).apply {
            text = "Données transférées : —"
            textSize = 15f
            setTextColor(Color.rgb(63, 169, 245))
            setPadding(0, dp(24), 0, dp(16))
        }
        content.addView(transferText)
        content.addView(TextView(requireContext()).apply {
            text = "Fais glisser vers la droite pour revenir aux forfaits."
            textSize = 13f
            setTextColor(Color.GRAY)
            gravity = Gravity.CENTER_HORIZONTAL
            setPadding(0, dp(32), 0, dp(8))
        })
        return root
    }

    override fun onSelectedTunnelChanged(oldTunnel: ObservableTunnel?, newTunnel: ObservableTunnel?) {
        // This screen observes the active tunnel directly in refreshConnectionStatus().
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
        statusText = null
        tunnelText = null
        transferText = null
        super.onDestroyView()
    }

    private suspend fun refreshConnectionStatus() {
        val status = statusText ?: return
        try {
            val activeTunnel: ObservableTunnel? =
                Application.getTunnelManager().getTunnels()
                    .firstOrNull { it.state == Tunnel.State.UP }
            if (activeTunnel == null) {
                status.text = "Déconnecté"
                tunnelText?.text = "Aucun tunnel WireGuard n’est actuellement actif."
                transferText?.text = "Données transférées : —"
                return
            }
            status.text = "Connecté"
            tunnelText?.text = "Tunnel actif : ${activeTunnel.name}"
            val stats = activeTunnel.getStatisticsAsync()
            transferText?.text = "Reçu : ${QuantityFormatter.formatBytes(stats.totalRx())}   ·   Envoyé : ${QuantityFormatter.formatBytes(stats.totalTx())}"
        } catch (_: Throwable) {
            status.text = "État indisponible"
            tunnelText?.text = "Impossible de lire l’état du tunnel pour le moment."
            transferText?.text = "Données transférées : —"
        }
    }
}
