package com.wireguard.android.fragment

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
    for (i in 0 until root.childCount) {
        setupNexusPlans(root.getChildAt(i), fragment)
    }
}

private fun showNexusPaymentSheet(fragment: Fragment, price: String, info: String) {
    val context = fragment.context ?: return
    val view = LayoutInflater.from(context).inflate(R.layout.nexus_payment_sheet, null)
    view.findViewById<TextView>(R.id.nexus_pay_plan).text = "$price · $info"

    val methods = view.findViewById<RadioGroup>(R.id.nexus_pay_methods)
    val receiver = view.findViewById<EditText>(R.id.nexus_pay_receiver)
    val payer = view.findViewById<EditText>(R.id.nexus_pay_payer)

    methods.setOnCheckedChangeListener { _, checkedId ->
        val mobile = checkedId == R.id.nexus_pay_mtn || checkedId == R.id.nexus_pay_orange
        payer.visibility = if (mobile) View.VISIBLE else View.GONE
    }

    val dialog = BottomSheetDialog(context)
    dialog.setContentView(view)

    view.findViewById<TextView>(R.id.nexus_pay_button).setOnClickListener {
        val checkedId = methods.checkedRadioButtonId
        val mobile = checkedId == R.id.nexus_pay_mtn || checkedId == R.id.nexus_pay_orange
        when {
            receiver.text.toString().trim().isEmpty() ->
                Toast.makeText(context, "Entre le numéro qui reçoit le forfait.", Toast.LENGTH_SHORT).show()
            mobile && payer.text.toString().trim().isEmpty() ->
                Toast.makeText(context, "Entre le numéro qui paie.", Toast.LENGTH_SHORT).show()
            else -> {
                Toast.makeText(context, "Le paiement sera bientôt disponible.", Toast.LENGTH_LONG).show()
                dialog.dismiss()
            }
        }
    }
    dialog.show()
}
