import os

import pytest
from PIL import Image

from analisador.ferramentas_imagem import (
    AVISO_SEM_GANHO,
    ErroImagem,
    ProcessadorImagensEmLote,
    arquivo_e_imagem,
    interpretar_largura_maxima,
    processar_imagem,
    validar_qualidade,
)
from analisador.ferramentas_pdf import ConversaoCancelada


@pytest.fixture
def criar_imagem(tmp_path):
    def _criar(nome="foto.png", tamanho=(400, 300), modo="RGB", cor=(200, 30, 30), ruido=False):
        caminho = str(tmp_path / nome)
        imagem = Image.new(modo, tamanho, cor if modo != "RGBA" else (*cor, 120))
        if ruido:  # foto "de verdade": compressível com perda
            imagem = Image.effect_noise(tamanho, 60).convert("RGB")
        imagem.save(caminho)
        return caminho
    return _criar


@pytest.mark.parametrize("nome, esperado", [
    ("a.JPG", True), ("a.webp", True), ("a.ico", True), ("a.bmp", True), ("a.pdf", False), ("a", False)])
def test_arquivo_e_imagem(nome, esperado):
    assert arquivo_e_imagem(nome) is esperado


@pytest.mark.parametrize("valor", [1, 100, "50"])
def test_validar_qualidade_aceita(valor):
    assert validar_qualidade(valor) == int(valor)


@pytest.mark.parametrize("valor", [0, 101, -5, "abc", None])
def test_validar_qualidade_rejeita(valor):
    with pytest.raises(ErroImagem):
        validar_qualidade(valor)


def test_interpretar_largura():
    assert interpretar_largura_maxima("") is None
    assert interpretar_largura_maxima(" 1080 ") == 1080
    for invalido in ("0", "-3", "12px"):
        with pytest.raises(ErroImagem):
            interpretar_largura_maxima(invalido)


@pytest.mark.parametrize("formato, pillow", [
    ("jpg", "JPEG"), ("png", "PNG"), ("webp", "WEBP"), ("bmp", "BMP"), ("ico", "ICO")])
def test_converte_para_cada_formato(criar_imagem, tmp_path, formato, pillow):
    destino = str(tmp_path / f"saida.{formato}")
    processar_imagem(criar_imagem(), destino, formato=formato)
    with Image.open(destino) as resultado:
        assert resultado.format == pillow


def test_transparencia_vira_fundo_branco_no_jpg(criar_imagem, tmp_path):
    origem = criar_imagem("transp.png", modo="RGBA", cor=(0, 0, 0))
    destino = str(tmp_path / "s.jpg")
    processar_imagem(origem, destino, formato="jpg")
    with Image.open(destino) as resultado:
        assert resultado.mode == "RGB"
        r, g, b = resultado.getpixel((5, 5))
        assert r > 100  # preto com alfa 120 sobre branco = cinza, não preto puro


def test_redimensiona_proporcional_e_nunca_aumenta(criar_imagem, tmp_path):
    destino = str(tmp_path / "s.png")
    processar_imagem(criar_imagem(tamanho=(2000, 1000)), destino, largura_maxima=1080)
    assert Image.open(destino).size == (1080, 540)
    processar_imagem(criar_imagem("p.png", tamanho=(300, 200)), destino, largura_maxima=1080)
    assert Image.open(destino).size == (300, 200)


def test_imagem_corrompida(tmp_path):
    lixo = tmp_path / "lixo.png"
    lixo.write_bytes(b"nao sou imagem")
    with pytest.raises(ErroImagem, match="Não foi possível abrir"):
        processar_imagem(str(lixo), str(tmp_path / "s.png"))


def test_formato_desconhecido(criar_imagem, tmp_path):
    with pytest.raises(ErroImagem, match="desconhecido"):
        processar_imagem(criar_imagem(), str(tmp_path / "s.tif"), formato="tif")


def test_cancelamento_antes_de_salvar(criar_imagem, tmp_path):
    def cancelar():
        raise ConversaoCancelada()
    with pytest.raises(ConversaoCancelada):
        processar_imagem(criar_imagem(), str(tmp_path / "s.png"), verificar_cancelamento=cancelar)
    assert not (tmp_path / "s.png").exists()


def test_lote_converte_e_isola_falhas(criar_imagem, tmp_path):
    boa = criar_imagem("boa.png")
    ruim = tmp_path / "ruim.png"
    ruim.write_bytes(b"x")
    saida = tmp_path / "saida"
    sucessos, falhas = ProcessadorImagensEmLote(str(saida)).converter([boa, str(ruim)], "webp")
    assert [os.path.basename(s.saida) for s in sucessos] == ["boa.webp"]
    assert falhas and falhas[0][0] == str(ruim)


def test_lote_comprimir_foto_reduz_peso(criar_imagem, tmp_path):
    foto = criar_imagem("foto.jpg", tamanho=(800, 600), ruido=True)
    sucessos, falhas = ProcessadorImagensEmLote(str(tmp_path / "s")).comprimir([foto], qualidade=20)
    assert falhas == []
    assert os.path.basename(sucessos[0].saida) == "foto (comprimida).jpg"
    assert "antes" in sucessos[0].detalhe


def test_lote_comprimir_sem_ganho_nao_gera_copia(criar_imagem, tmp_path):
    # JPG salvo com qualidade 75: "comprimir" com qualidade 95 só aumentaria o arquivo.
    foto = criar_imagem("foto.jpg", tamanho=(300, 200), ruido=True)
    sucessos, _ = ProcessadorImagensEmLote(str(tmp_path / "s")).comprimir([foto], qualidade=95)
    assert sucessos[0].saida == "" and sucessos[0].aviso == AVISO_SEM_GANHO


def test_lote_comprimir_redimensionando_sempre_gera(criar_imagem, tmp_path):
    lisa = criar_imagem("lisa.png", tamanho=(2000, 100))
    sucessos, _ = ProcessadorImagensEmLote(str(tmp_path / "s")).comprimir([lisa], 80, largura_maxima=500)
    assert Image.open(sucessos[0].saida).width == 500


def test_lote_cancelado_leva_concluidos(criar_imagem, tmp_path):
    a, b = criar_imagem("a.png"), criar_imagem("b.png")
    lote = ProcessadorImagensEmLote(str(tmp_path / "s"))

    def iniciar(indice, _total, _arquivo):
        if indice == 2:
            lote.cancelar()
    with pytest.raises(ConversaoCancelada) as erro:
        lote.converter([a, b], "jpg", ao_iniciar_item=iniciar)
    assert [s.origem for s in erro.value.concluidos] == [a]


def test_png_16_bits_para_jpg(tmp_path):
    origem = str(tmp_path / "16bits.png")
    Image.new("I;16", (40, 30), 40000).save(origem)
    destino = str(tmp_path / "s.jpg")
    processar_imagem(origem, destino, formato="jpg")
    assert Image.open(destino).mode == "RGB"


def test_comprimir_segue_a_extensao_do_nome(tmp_path):
    falso_jpg = str(tmp_path / "foto.jpg")
    Image.effect_noise((300, 200), 60).convert("RGB").save(falso_jpg, format="PNG")  # PNG com nome .jpg
    sucessos, _ = ProcessadorImagensEmLote(str(tmp_path / "s")).comprimir([falso_jpg], qualidade=30)
    assert Image.open(sucessos[0].saida).format == "JPEG"


def test_mantem_perfil_de_cor(tmp_path):
    from PIL import ImageCms

    perfil = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    origem = str(tmp_path / "p3.jpg")
    Image.new("RGB", (50, 50), "red").save(origem, icc_profile=perfil)
    destino = str(tmp_path / "s.webp")
    processar_imagem(origem, destino, formato="webp")
    assert Image.open(destino).info.get("icc_profile") == perfil


def test_bomba_de_descompressao(tmp_path, monkeypatch, criar_imagem):
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 10)
    with pytest.raises(ErroImagem, match="grande demais"):
        processar_imagem(criar_imagem(tamanho=(100, 100)), str(tmp_path / "s.png"))
