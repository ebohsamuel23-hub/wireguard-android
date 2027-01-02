package com.wireguard.android.activity

import android.graphics.Color
import android.os.Bundle
import android.view.Gravity
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity

class NexusNotificationsActivity : AppCompatActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        title = "Notifications"
        val muted = Color.rgb(184, 199, 221)
        val content = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(22), dp(24), dp(22), dp(28))
            setBackgroundColor(Color.rgb(10, 18, 34))
        }
        content.addView(TextView(this).apply {
            text = "Centre de notifications"
            textSize = 25f
            setTextColor(Color.WHITE)
            setTypeface(typeface, android.graphics.Typeface.BOLD)
        })
        content.addView(TextView(this).apply {
            text = "Retrouve ici les informations importantes concernant ton compte et tes forfaits NEXUS."
            textSize = 14f
            setTextColor(muted)
        }, params(8))
        addCategory(content, "ACHATS ET PAIEMENTS", "Confirmation de réception et de traitement d’un paiement.", muted)
        addCategory(content, "ACTIVATION", "Confirmation lorsqu’un forfait est activé sur ton compte.", muted)
        addCategory(content, "FORFAITS ET EXPIRATION", "Alertes avant la fin d’un forfait et lorsqu’il expire.", muted)
        content.addView(TextView(this).apply {
            text = "Aucune notification pour le moment.\n\nLes nouvelles notifications apparaîtront ici dès que le service sera connecté."
            textSize = 15f
            gravity = Gravity.CENTER
            setTextColor(muted)
            setPadding(dp(18), dp(30), dp(18), dp(30))
            setBackgroundColor(Color.rgb(20, 32, 52))
        }, params(22))
        setContentView(ScrollView(this).apply { addView(content) })
    }

    private fun addCategory(root: LinearLayout, heading: String, detail: String, muted: Int) {
        root.addView(TextView(this).apply {
            text = heading
            textSize = 12f
            letterSpacing = 0.08f
            setTextColor(Color.rgb(142, 92, 247))
            setTypeface(typeface, android.graphics.Typeface.BOLD)
        }, params(24))
        root.addView(TextView(this).apply {
            text = detail
            textSize = 14f
            setTextColor(muted)
        }, params(5))
    }

    private fun dp(value: Int): Int = (value * resources.displayMetrics.density).toInt()
    private fun params(top: Int) = LinearLayout.LayoutParams(
        LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
    ).apply { topMargin = dp(top) }
}
