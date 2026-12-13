for (const seletor of document.querySelectorAll('[data-tipo-conta]')) {
    const campos = seletor.form?.querySelector('[data-campos-despesa]');
    if (!campos) continue;

    function atualizar() {
        const despesa = seletor.selectedOptions[0]?.dataset.natureza === 'despesa';
        campos.hidden = !despesa;
        for (const campo of campos.querySelectorAll('select, input')) campo.disabled = !despesa;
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

const novoLancamento = document.getElementById('novo-lancamento');
document.querySelector('a[href="#novo-lancamento"]')?.addEventListener('click', () => {
    if (novoLancamento) novoLancamento.open = true;
});
