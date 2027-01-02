package com.wireguard.android.fragment

import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.RadioGroup
import android.widget.TextView
import android.widget.Toast
import androidx.fragment.app.Fragment
import com.google.android.material.bottomsheet.BottomSheetDialog
import com.wireguard.android.R
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

fun setupNexusPlans(root: View, fragment: Fragment) {
    if (root !is ViewGroup) return
    if (root is LinearLayout && root.childCount == 3) {
        val price = root.getChildAt(0)
        val info = root.getChildAt(1)
        val button = root.getChildAt(2)
        if (price is TextView && info is TextView && button is TextView &&
            button.text.toString() == "Activer"
        ) {
            button.setOnClickListener {
                showNexusPaymentSheet(fragment, price.text.toString(), info.text.toString())
            }
            return
        }
    }
    for (i in 0 until root.childCount) setupNexusPlans(root.getChildAt(i), fragment)
}

private fun showNexusPaymentSheet(fragment: Fragment, price: String, info: String) {
    val context = fragment.context ?: return
    val view = LayoutInflater.from(context).inflate(R.layout.nexus_payment_sheet, null)
    view.findViewById<TextView>(R.id.nexus_pay_plan).text = "$price · $info"

    val methods = view.findViewById<RadioGroup>(R.id.nexus_pay_methods)
    val receiver = view.findViewById<EditText>(R.id.nexus_pay_receiver)
    val payer = view.findViewById<EditText>(R.id.nexus_pay_payer)
    val submit = view.findViewById<TextView>(R.id.nexus_pay_button)
    val dialog = BottomSheetDialog(context)
    dialog.setContentView(view)

    methods.setOnCheckedChangeListener { _, checkedId ->
        payer.visibility = if (checkedId == R.id.nexus_pay_mtn || checkedId == R.id.nexus_pay_orange)
            View.VISIBLE else View.GONE
    }

    submit.setOnClickListener {
        val checkedId = methods.checkedRadioButtonId
        val provider = when (checkedId) {
            R.id.nexus_pay_mtn -> "mtn_momo"
            R.id.nexus_pay_orange -> "orange_money"
            else -> null
        }
        val planCode = nexusPlanCode(price, info)
        val recipientPhone = receiver.text.toString().trim()
        val payerPhone = payer.text.toString().trim()
        when {
            provider == null -> Toast.makeText(context, "Choisis un moyen de paiement.", Toast.LENGTH_SHORT).show()
            planCode == null -> Toast.makeText(context, "Ce forfait n’est pas encore associé à un code serveur.", Toast.LENGTH_LONG).show()
            recipientPhone.isBlank() -> Toast.makeText(context, "Entre le numéro qui reçoit le forfait.", Toast.LENGTH_SHORT).show()
            payerPhone.isBlank() -> Toast.makeText(context, "Entre le numéro qui paie.", Toast.LENGTH_SHORT).show()
            else -> submitNexusPayment(fragment, dialog, submit, provider, payerPhone, recipientPhone, planCode)
        }
    }
    dialog.show()
}

private fun nexusPlanCode(price: String, info: String): String? {
    val normalizedPrice = price.replace(" ", "").uppercase()
    val normalizedInfo = info.lowercase().replace("·", " ").replace(Regex("\\s+"), " ").trim()
    return when {
        normalizedPrice == "50F" && normalizedInfo.contains("100 mo") -> "24h_50"
        normalizedPrice == "100F" && normalizedInfo.contains("200 mo") -> "24h_100"
        normalizedPrice == "150F" && normalizedInfo.contains("300 mo") -> "3j_150"
        normalizedPrice == "200F" && normalizedInfo.contains("400 mo") -> "3j_200"
        normalizedPrice == "250F" && normalizedInfo.contains("500 mo") -> "3j_250"
        normalizedPrice == "350F" && normalizedInfo.contains("1 go") -> "30j_350"
        normalizedPrice == "700F" && normalizedInfo.contains("2 go") -> "30j_700"
        normalizedPrice == "1050F" && normalizedInfo.contains("3 go") -> "30j_1050"
        normalizedPrice == "1400F" && normalizedInfo.contains("4 go") -> "30j_1400"
        normalizedPrice == "2500F" && normalizedInfo.contains("illimité") -> "illimite"
        normalizedPrice == "250F" && normalizedInfo.contains("3 go") && normalizedInfo.contains("nuit") -> "nuit_250"
        else -> null
    }
}

private fun submitNexusPayment(
    fragment: Fragment,
    dialog: BottomSheetDialog,
    submit: TextView,
    provider: String,
    payerPhone: String,
    recipientPhone: String,
    planCode: String
) {
    val context = fragment.context ?: return
    val api = context.getSharedPreferences("nexus_notification_connection", android.content.Context.MODE_PRIVATE)
        .getString("api_url", "").orEmpty().trimEnd('/')
    val token = NexusPaymentTokenVault.read(context)
    if (!api.startsWith("https://") || token.isNullOrBlank()) {
        Toast.makeText(context, "Connecte d’abord le compte NEXUS dans le centre de notifications avec l’adresse HTTPS et le jeton client.", Toast.LENGTH_LONG).show()
        return
    }

    submit.isEnabled = false
    submit.text = "Envoi en cours…"
    Thread {
        var message = "Impossible d’envoyer la demande."
        var success = false
        try {
            val payload = JSONObject().apply {
                put("provider", provider)
                put("payer_phone_number", payerPhone)
                put("recipient_phone_number", recipientPhone)
                put("plan_code", planCode)
                // Le pays est volontairement omis : le backend applique son pays par défaut.
                // Le montant n'est jamais envoyé par l'application.
            }
            val connection = (URL("$api/client/payments").openConnection() as HttpURLConnection).apply {
                requestMethod = "POST"
                connectTimeout = 15000
                readTimeout = 15000
                doOutput = true
                setRequestProperty("Authorization", "Bearer $token")
                setRequestProperty("Content-Type", "application/json")
                setRequestProperty("Accept", "application/json")
                outputStream.use { it.write(payload.toString().toByteArray(Charsets.UTF_8)) }
            }
            val code = connection.responseCode
            val body = (if (code in 200..299) connection.inputStream else connection.errorStream)
                ?.bufferedReader()?.use { it.readText() }.orEmpty()
            connection.disconnect()
            if (code in 200..299) {
                val response = JSONObject(body)
                val reference = response.optString("reference", "")
                message = if (reference.isNotBlank()) "Demande de paiement créée. Référence : $reference"
                    else "Demande de paiement transmise au serveur."
                success = true
            } else {
                val detail = runCatching { JSONObject(body).optString("detail") }.getOrNull().orEmpty()
                message = when (code) {
                    401 -> "Session client refusée. Reconnecte ton compte NEXUS."
                    403 -> "Le numéro bénéficiaire ne correspond pas au numéro associé à ton compte NEXUS."
                    409 -> detail.ifBlank { "Le compte ou le tarif de ce forfait doit être configuré sur le serveur." }
                    503 -> "Le paiement client n’est pas encore activé sur le serveur. Aucun paiement n’a été lancé."
                    else -> detail.ifBlank { "Erreur serveur HTTP $code." }
                }
            }
        } catch (error: Exception) {
            message = "Connexion au backend impossible : ${error.message ?: "erreur réseau"}"
        }
        val finalMessage = message
        val finalSuccess = success
        fragment.activity?.runOnUiThread {
            Toast.makeText(context, finalMessage, Toast.LENGTH_LONG).show()
            submit.isEnabled = true
            submit.text = "Payer"
            if (finalSuccess) dialog.dismiss()
        }
    }.start()
}

private object NexusPaymentTokenVault {
    private const val STORE = "nexus_client_token_vault"
    private const val ALIAS = "nexus_client_notification_token"

    fun read(context: android.content.Context): String? {
        val value = context.getSharedPreferences(STORE, android.content.Context.MODE_PRIVATE)
            .getString("token", null) ?: return null
        return try {
            val parts = value.split(":")
            if (parts.size != 2) return null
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
