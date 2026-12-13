function abrirMovimento() {
    const id = window.location.hash.slice(1);
    const movimento = document.getElementById(id);
    if (movimento instanceof HTMLDetailsElement) movimento.open = true;
}

abrirMovimento();
window.addEventListener("hashchange", abrirMovimento);

for (const formulario of document.querySelectorAll("form[data-prever]")) {
    const saida = formulario.querySelector("output");
    const inicial = saida.textContent;
    const atualizar = () => {
        const data = formulario.elements.namedItem("data").value.trim();
        const valor = formulario.elements.namedItem("valor").value.trim();
        if (!data || !valor) {
            saida.textContent = inicial;
            return;
        }
        const efeito = formulario.dataset.prever;
        const rotulo = efeito === "correcao" ? "Nova baixa" : `${efeito} no caixa`;
        saida.textContent = `${rotulo} de R$ ${valor} em ${data}.`;
    };
    formulario.addEventListener("input", atualizar);
    atualizar();
}
