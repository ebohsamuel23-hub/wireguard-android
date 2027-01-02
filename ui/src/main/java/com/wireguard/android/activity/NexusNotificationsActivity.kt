package com.wireguard.android.activity

import android.graphics.Color
import android.os.Bundle
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import android.view.Gravity
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import org.json.JSONArray
import java.net.HttpURLConnection
import java.net.URL
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

class NexusNotificationsActivity : AppCompatActivity() {
    private lateinit var apiInput: EditText
    private lateinit var tokenInput: EditText
    private lateinit var feed: LinearLayout
    private lateinit var status: TextView
    private val prefs by lazy { getSharedPreferences("nexus_notification_connection", MODE_PRIVATE) }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        title = "Notifications"
        val muted = Color.rgb(184, 199, 221)
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(20), dp(20), dp(20), dp(24))
            setBackgroundColor(Color.rgb(10, 18, 34))
        }
        root.addView(TextView(this).apply {
            text = "Centre de notifications"
            textSize = 25f
            setTextColor(Color.WHITE)
            setTypeface(typeface, android.graphics.Typeface.BOLD)
        })
        root.addView(TextView(this).apply {
            text = "Connecte ton compte pour consulter les alertes d’achat, d’activation et d’expiration."
            textSize = 14f
            setTextColor(muted)
        }, params(8))
        apiInput = EditText(this).apply {
            hint = "Adresse HTTPS du backend NEXUS"
            setSingleLine(true)
            inputType = android.text.InputType.TYPE_CLASS_TEXT or android.text.InputType.TYPE_TEXT_VARIATION_URI
            setText(prefs.getString(KEY_API, ""))
            setTextColor(Color.WHITE)
            setHintTextColor(muted)
            setBackgroundColor(Color.rgb(27, 40, 62))
            setPadding(dp(12), dp(10), dp(12), dp(10))
        }
        root.addView(apiInput, params(18))
        tokenInput = EditText(this).apply {
            hint = "Jeton d’accès client"
            setSingleLine(true)
            inputType = android.text.InputType.TYPE_CLASS_TEXT or android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD
            setTextColor(Color.WHITE)
            setHintTextColor(muted)
            setBackgroundColor(Color.rgb(27, 40, 62))
            setPadding(dp(12), dp(10), dp(12), dp(10))
        }
        root.addView(tokenInput, params(8))
        root.addView(Button(this).apply {
            text = "Enregistrer et actualiser"
            setOnClickListener { connectAndLoad() }
        }, params(10))
        status = TextView(this).apply {
            text = "Les notifications apparaîtront ici après connexion."
            textSize = 13f
            setTextColor(Color.rgb(255, 190, 110))
        }
        root.addView(status, params(12))
        feed = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        root.addView(feed, params(12))
        setContentView(ScrollView(this).apply { addView(root) })
        val savedToken = TokenVault.read(this)
        if (!savedToken.isNullOrBlank() && !prefs.getString(KEY_API, "").isNullOrBlank()) {
            tokenInput.hint = "Jeton enregistré (saisir un nouveau pour le remplacer)"
            loadNotifications(savedToken)
        }
    }

    private fun connectAndLoad() {
        val api = apiInput.text.toString().trim().trimEnd('/')
        val token = tokenInput.text.toString().trim().ifBlank { TokenVault.read(this).orEmpty() }
        if (!api.startsWith("https://")) {
            status.text = "Pour protéger ton jeton, l’adresse du backend doit commencer par https://."
            return
        }
        if (token.length < 32) {
            status.text = "Jeton client invalide ou manquant."
            return
        }
        prefs.edit().putString(KEY_API, api).apply()
        if (tokenInput.text.toString().isNotBlank()) TokenVault.write(this, token)
        status.text = "Connexion au serveur…"
        loadNotifications(token)
    }

    private fun loadNotifications(token: String) {
        val api = prefs.getString(KEY_API, "").orEmpty().ifBlank { apiInput.text.toString().trim().trimEnd('/') }
        if (!api.startsWith("https://")) {
            status.text = "Renseigne l’adresse HTTPS du backend NEXUS."
            return
        }
        Thread {
            try {
                val connection = (URL("$api/client/notifications").openConnection() as HttpURLConnection).apply {
                    requestMethod = "GET"
                    connectTimeout = 12000
                    readTimeout = 12000
                    setRequestProperty("Authorization", "Bearer $token")
                    setRequestProperty("Accept", "application/json")
                }
                val code = connection.responseCode
                val body = (if (code in 200..299) connection.inputStream else connection.errorStream)
                    ?.bufferedReader()?.use { it.readText() }.orEmpty()
                connection.disconnect()
                if (code !in 200..299) throw IllegalStateException(
                    if (code == 401) "Jeton refusé. Vérifie le jeton transmis par NEXUS ADMIN."
                    else "Le serveur a répondu : HTTP $code"
                )
                val rows = JSONArray(body)
                runOnUiThread {
                    feed.removeAllViews()
                    status.text = if (rows.length() == 0) "Aucune notification pour le moment." else "${rows.length()} notification(s)"
                    for (i in 0 until rows.length()) addNotification(rows.getJSONObject(i), token)
                }
            } catch (error: Exception) {
                runOnUiThread { status.text = "Connexion impossible : ${error.message ?: "erreur réseau"}" }
            }
        }.start()
    }

    private fun addNotification(item: org.json.JSONObject, token: String) {
        val card = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(14), dp(12), dp(14), dp(12))
            setBackgroundColor(Color.rgb(20, 32, 52))
        }
        val title = TextView(this).apply {
            text = item.optString("title", "Notification NEXUS")
            textSize = 16f
            setTextColor(Color.WHITE)
            setTypeface(typeface, android.graphics.Typeface.BOLD)
        }
        val message = TextView(this).apply {
            text = item.optString("message", "")
            textSize = 14f
            setTextColor(Color.rgb(184, 199, 221))
        }
        val readAt = item.optString("read_at", "")
        val id = item.optLong("id", 0L)
        card.addView(title)
        card.addView(message, params(6))
        card.addView(TextView(this).apply {
            text = item.optString("created_at", "")
            textSize = 11f
            setTextColor(Color.rgb(142, 160, 188))
        }, params(8))
        if (readAt.isBlank() && id > 0) {
            card.addView(Button(this).apply {
                text = "Marquer comme lue"
                setOnClickListener { markRead(id, token) }
            }, params(8))
        } else {
            card.addView(TextView(this).apply {
                text = "Lue"
                setTextColor(Color.rgb(63, 169, 245))
            }, params(8))
        }
        feed.addView(card, params(10))
    }

    private fun markRead(id: Long, token: String) {
        val api = prefs.getString(KEY_API, "").orEmpty()
        status.text = "Mise à jour…"
        Thread {
            try {
                val connection = (URL("$api/client/notifications/read").openConnection() as HttpURLConnection).apply {
                    requestMethod = "POST"
                    connectTimeout = 12000
                    readTimeout = 12000
                    doOutput = true
                    setRequestProperty("Authorization", "Bearer $token")
                    setRequestProperty("Content-Type", "application/json")
                    outputStream.use { it.write("{\"notification_id\":$id}".toByteArray(Charsets.UTF_8)) }
                }
                val code = connection.responseCode
                connection.disconnect()
                if (code !in 200..299) throw IllegalStateException("HTTP $code")
                runOnUiThread { status.text = "Notification marquée comme lue."; loadNotifications(token) }
            } catch (error: Exception) {
                runOnUiThread { status.text = "Impossible de mettre à jour : ${error.message}" }
            }
        }.start()
    }

    private fun dp(value: Int): Int = (value * resources.displayMetrics.density).toInt()
    private fun params(top: Int) = LinearLayout.LayoutParams(
        LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
    ).apply { topMargin = dp(top) }

    private object TokenVault {
        private const val STORE = "nexus_client_token_vault"
        private const val ALIAS = "nexus_client_notification_token"
        fun write(activity: NexusNotificationsActivity, token: String) {
            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(Cipher.ENCRYPT_MODE, key())
            val encrypted = cipher.doFinal(token.toByteArray(Charsets.UTF_8))
            val value = Base64.encodeToString(cipher.iv, Base64.NO_WRAP) + ":" +
                Base64.encodeToString(encrypted, Base64.NO_WRAP)
            activity.getSharedPreferences(STORE, MODE_PRIVATE).edit().putString("token", value).apply()
        }
        fun read(activity: NexusNotificationsActivity): String? {
            val value = activity.getSharedPreferences(STORE, MODE_PRIVATE).getString("token", null) ?: return null
            return try {
                val parts = value.split(":")
                val cipher = Cipher.getInstance("AES/GCM/NoPadding")
                cipher.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, Base64.decode(parts[0], Base64.NO_WRAP)))
                String(cipher.doFinal(Base64.decode(parts[1], Base64.NO_WRAP)), Charsets.UTF_8)
            } catch (_: Exception) { null }
        }
        private fun key(): SecretKey {
            val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
            val existing = store.getKey(ALIAS, null) as? SecretKey
            if (existing != null) return existing
            val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
            generator.init(KeyGenParameterSpec.Builder(
                ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT
            ).setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setRandomizedEncryptionRequired(true).build())
            return generator.generateKey()
        }
    }

    companion object {
        private const val KEY_API = "api_url"
    }
}
