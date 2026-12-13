for (const seletor of document.querySelectorAll('[data-tipo-conta]')) {
    const campos = seletor.form?.querySelector('[data-campos-despesa]');
    const dia = seletor.form?.querySelector('[data-dia-padrao]');
    if (!campos && !dia) continue;

    function atualizar() {
        const natureza = seletor.selectedOptions[0]?.dataset.natureza;
        if (dia) {
            const rotulos = {receita: 'Dia esperado do recebimento', despesa: 'Dia do vencimento'};
            dia.textContent = rotulos[natureza] || 'Dia do mês';
        }
        if (campos) {
            campos.hidden = natureza !== 'despesa';
            for (const campo of campos.querySelectorAll('select, input')) campo.disabled = campos.hidden;
        }
    }

    seletor.addEventListener('change', atualizar);
    atualizar();
}

for (const seletor of document.querySelectorAll('[data-ciclo-lancamento]')) {
    const limite = seletor.form.querySelector('[data-limite-ciclo]');
    const data = limite.querySelector('input[name="limite"]');

    function atualizarLimite() {
        const repete = seletor.value !== 'unico';
        limite.hidden = !repete;
        data.disabled = !repete;
        data.required = repete;
    }

    seletor.addEventListener('change', atualizarLimite);
    atualizarLimite();
}
