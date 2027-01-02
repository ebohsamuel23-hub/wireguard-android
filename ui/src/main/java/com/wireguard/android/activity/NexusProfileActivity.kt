/*
 * NEXUS local profile registration.
 * Contact details are saved on this device; no SMS or email verification is sent.
 */
package com.wireguard.android.activity

import android.content.Intent
import android.os.Bundle
import android.text.InputType
import android.view.Gravity
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView
import android.util.Patterns
import androidx.appcompat.app.AppCompatActivity

class NexusProfileActivity : AppCompatActivity() {
    private lateinit var phoneInput: EditText
    private lateinit var emailInput: EditText
    private lateinit var status: TextView

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        buildScreen()
    }

    private fun buildScreen() {
        val content = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(24), dp(24), dp(24), dp(24))
        }
        content.addView(TextView(this).apply {
            text = "Créer ton profil NEXUS"
            textSize = 26f
        }, matchWidth())
        content.addView(TextView(this).apply {
            text = "Enregistre ton numéro et ton adresse e-mail pour retrouver tes informations."
            textSize = 15f
        }, withTopMargin())

        phoneInput = EditText(this).apply {
            hint = "Numéro au format international (+...)"
            inputType = InputType.TYPE_CLASS_PHONE
            setSingleLine(true)
            setText(getSharedPreferences(PREFS, MODE_PRIVATE).getString(KEY_PHONE, ""))
        }
        content.addView(phoneInput, withTopMargin())

        emailInput = EditText(this).apply {
            hint = "Adresse e-mail"
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_EMAIL_ADDRESS
            setSingleLine(true)
            setText(getSharedPreferences(PREFS, MODE_PRIVATE).getString(KEY_EMAIL, ""))
        }
        content.addView(emailInput, withTopMargin())

        val saveButton = Button(this).apply {
            text = "Enregistrer et continuer"
            setOnClickListener { saveProfile() }
        }
        content.addView(saveButton, withTopMargin())
        status = TextView(this).apply { textSize = 14f }
        content.addView(status, withTopMargin())
        setContentView(content)
    }

    private fun saveProfile() {
        val phone = phoneInput.text.toString().trim()
        val email = emailInput.text.toString().trim()
        if (!PHONE_PATTERN.matches(phone)) {
            status.text = "Entre un numéro valide avec l'indicatif international, par exemple +237..."
            return
        }
        if (!Patterns.EMAIL_ADDRESS.matcher(email).matches()) {
            status.text = "Entre une adresse e-mail valide."
            return
        }
        getSharedPreferences(PREFS, MODE_PRIVATE).edit()
            .putString(KEY_PHONE, phone)
            .putString(KEY_EMAIL, email)
            .apply()
        startActivity(Intent(this, MainActivity::class.java))
        finish()
    }

    private fun dp(value: Int): Int = (value * resources.displayMetrics.density).toInt()
    private fun matchWidth() = LinearLayout.LayoutParams(
        LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
    )
    private fun withTopMargin() = matchWidth().apply { topMargin = dp(14) }

    companion object {
        const val PREFS = "nexus_profile"
        const val KEY_PHONE = "phone"
        const val KEY_EMAIL = "email"
        private val PHONE_PATTERN = Regex("^\\+[1-9][0-9]{7,14}$")
    }
}
