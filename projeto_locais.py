import streamlit as st
import time
import pandas as pd
import io
import folium
from streamlit_folium import st_folium
from bson import ObjectId

from funcoes_auxiliares import (
    conectar_mongo_coruja,
    sidebar_projeto,
    # ajustar_altura_data_editor,

    # Google Drive
    obter_servico_drive,
    obter_ou_criar_pasta,
    obter_pasta_locais,
    obter_pasta_projeto,
    enviar_arquivo_drive,
    gerar_link_drive,
    conectar_mongo_portal_ispn
)


st.set_page_config(page_title="Locais", page_icon=":material/map:")


# ###################################################################################################
# SIDEBAR DA PÁGINA DO PROJETO
# ###################################################################################################


sidebar_projeto()


###########################################################################################################
# CONFIGURAÇÕES DO STREAMLIT
###########################################################################################################


# Traduzindo o texto do st.file_uploader
# Texto interno
st.markdown("""
<style>
/* Esconde o texto padrão */
[data-testid="stFileUploaderDropzone"] div div::before {
    content: "Arraste e solte os arquivos aqui";
    color: rgba(49, 51, 63, 0.7);
    font-size: 0.9rem;
    font-weight: 400;
    position: absolute;
    top: 50px;              /* fixa no topo */
    left: 50%;
    transform: translate(-50%, 10%);
    pointer-events: none;
}
/* Esconde o texto original */
[data-testid="stFileUploaderDropzone"] div div span {
    visibility: hidden !important;
}
</style>
""", unsafe_allow_html=True)

# Traduzindo Botão do file_uploader
st.markdown("""
<style>
/* Alvo: apenas o botão dentro do componente de upload */
section[data-testid="stFileUploaderDropzone"] button[data-testid="stBaseButton-secondary"] {
    font-size: 0px !important;   /* esconde o texto original */
    padding-left: 14px !important;
    padding-right: 14px !important;
    min-width: 160px !important;
}
/* Insere o texto traduzido */
section[data-testid="stFileUploaderDropzone"] button[data-testid="stBaseButton-secondary"]::after {
    content: "Selecionar arquivo";
    font-size: 14px !important;
    color: inherit;
}
</style>
""", unsafe_allow_html=True)




###########################################################################################################
# CONEXÃO COM O BANCO DE DADOS MONGODB
###########################################################################################################

# Conecta-se ao banco de dados MongoDB (usa cache automático para melhorar performance)
db = conectar_mongo_coruja()

# Coleção de projetos
col_projetos = db["projetos"]

# Coleção de organizações
col_organizacoes = db["organizacoes"] 

db_jatai = conectar_mongo_portal_ispn()

# Coleção de UFs e Municípios
col_ufs_munic = db_jatai["ufs_municipios"]


###########################################################################################################
# CARREGAMENTO DE DADOS
###########################################################################################################


# Capturando o código do projeto e os dados do projeto
id_projeto_atual = st.session_state.get("projeto_atual")

if not id_projeto_atual:
    st.error("Nenhum projeto selecionado.")
    st.stop()

id_projeto_atual = ObjectId(id_projeto_atual)

if not id_projeto_atual:
    st.error("Nenhum projeto selecionado.")
    st.stop()
    

df_projeto = pd.DataFrame(
    list(
        col_projetos.find(
            {"_id": id_projeto_atual}
        )
    )
)

projeto = col_projetos.find_one(
    {"_id": id_projeto_atual},
    {
        "codigo": 1,
        "sigla": 1,
        "locais": 1
    }
) or {}



# --------------------------------------------------
# COLEÇÃO COM UFs E MUNICÍPIOS (IBGE)
# --------------------------------------------------

docs = list(col_ufs_munic.find({}))

lista_ufs = []
lista_municipios = []

for doc in docs:
    if "ufs" in doc:
        lista_ufs = doc["ufs"]
    elif "municipios" in doc:
        lista_municipios = doc["municipios"]

# --------------------------------------------------
# SIGLA DA UF (APENAS PARA FORMATAÇÃO)
# --------------------------------------------------
sigla_por_codigo_uf = {
    "11": "RO", "12": "AC", "13": "AM", "14": "RR", "15": "PA", "16": "AP", "17": "TO",
    "21": "MA", "22": "PI", "23": "CE", "24": "RN", "25": "PB", "26": "PE", "27": "AL",
    "28": "SE", "29": "BA",
    "31": "MG", "32": "ES", "33": "RJ", "35": "SP",
    "41": "PR", "42": "SC", "43": "RS",
    "50": "MS", "51": "MT", "52": "GO", "53": "DF",
}

locais = projeto.get("locais", {})


###########################################################################################################
# FUNÇÕES
###########################################################################################################



def extrair_lat_long_google_maps(link):
    try:
        # Extrai a parte após o "@"
        coordenadas = link.split("@")[1].split(",")
        latitude = coordenadas[0]
        longitude = coordenadas[1]
        return latitude, longitude
    except (IndexError, AttributeError):
        return None, None


# -------------------------------------------------------------------------------
# DIÁLOGO — EDITAR ESTADOS
# -------------------------------------------------------------------------------

@st.dialog("Editar Estados", width="medium")
def dialog_editar_estados():

    # st.write("Selecione os estados de atuação do projeto.")
    st.write("")

    nomes_estados = sorted(
        [uf["nome_uf"] for uf in lista_ufs],
        key=lambda x: x.lower()
    )

    estados_default = [
        e["nome_estado"]
        for e in locais.get("estados", [])
        if e.get("nome_estado") in nomes_estados
    ]

    estados_selecionados = st.multiselect(
        "Selecione os estados de atuação do projeto",
        options=nomes_estados,
        default=estados_default,
        placeholder="Selecione os estados"
    )

    st.write("")

    if st.button(
        "Salvar",
        icon=":material/save:",
        key="salvar_estados_dialogo"
    ):

        estados_para_salvar = [
            {
                "codigo_uf": int(uf["codigo_uf"]),
                "nome_estado": uf["nome_uf"]
            }
            for uf in lista_ufs
            if uf["nome_uf"] in estados_selecionados
        ]

        col_projetos.update_one(
            {"_id": id_projeto_atual},
            {
                "$set": {
                    "locais.estados": estados_para_salvar
                }
            }
        )

        st.success("Estados atualizados com sucesso!", icon=":material/check:")
        time.sleep(3)
        st.rerun()


@st.dialog("Editar Municípios", width="medium")
def dialog_editar_municipios():

    st.write("")

    # --------------------------------------------------
    # MAPA "Nome - UF" -> código do município
    # --------------------------------------------------
    codigo_por_nome = {
        f"{m['nome_municipio']} - {sigla_por_codigo_uf.get(str(m['codigo_municipio'])[:2], '')}":
            int(m["codigo_municipio"])
        for m in lista_municipios
    }

    nomes_municipios = sorted(codigo_por_nome.keys(), key=lambda x: x.lower())

    # --------------------------------------------------
    # MUNICÍPIO PRINCIPAL
    # --------------------------------------------------
    principal_atual = (locais.get("municipio_principal") or {}).get("nome_municipio")

    index_principal = (
        nomes_municipios.index(principal_atual)
        if principal_atual in nomes_municipios
        else None
    )

    municipio_principal = st.selectbox(
        "Município principal",
        options=nomes_municipios,
        index=index_principal,
        placeholder="Selecione o município principal"
    )

    # --------------------------------------------------
    # DEMAIS MUNICÍPIOS
    # --------------------------------------------------
    municipios_default = [
        m["nome_municipio"]
        for m in locais.get("municipios", [])
        if m.get("nome_municipio") in nomes_municipios
    ]

    municipios_selecionados = st.multiselect(
        "Selecione os municípios de atuação do projeto",
        options=nomes_municipios,
        default=municipios_default,
        placeholder="Selecione os municípios"
    )

    st.write("")

    if st.button(
        "Salvar",
        icon=":material/save:",
        key="salvar_municipios_dialogo"
    ):

        # Garante que o município principal também esteja na lista de municípios
        if municipio_principal and municipio_principal not in municipios_selecionados:
            municipios_selecionados.append(municipio_principal)

        municipios_para_salvar = [
            {
                "codigo_municipio": codigo_por_nome[nome],
                "nome_municipio": nome
            }
            for nome in municipios_selecionados
        ]

        principal_para_salvar = (
            {
                "codigo_municipio": codigo_por_nome[municipio_principal],
                "nome_municipio": municipio_principal
            }
            if municipio_principal
            else None
        )

        col_projetos.update_one(
            {"_id": id_projeto_atual},
            {
                "$set": {
                    "locais.municipio_principal": principal_para_salvar,
                    "locais.municipios": municipios_para_salvar
                }
            }
        )

        st.success("Municípios atualizados com sucesso!", icon=":material/check:")
        time.sleep(2)
        st.rerun()



@st.dialog("Localidades e Comunidades", width="medium")
def dialog_editar_localidades():

    abas = st.tabs(["Cadastrar", "Excluir"])

    # =============================================================================
    # ABA — CADASTRAR
    # =============================================================================
    with abas[0]:

        # --------------------------------------------------
        # MUNICÍPIOS DISPONÍVEIS (Nome - UF)
        # --------------------------------------------------
        municipios_opcoes = sorted(
            [
                f"{m['nome_municipio']} - {sigla_por_codigo_uf.get(str(m['codigo_municipio'])[:2], '')}"
                for m in lista_municipios
            ],
            key=lambda x: x.lower()
        )

        # --------------------------------------------------
        # CAMPOS BÁSICOS
        # --------------------------------------------------
        nome_localidade = st.text_input(
            "Nome da localidade ou comunidade",
            placeholder="Ex: Comunidade Novo Horizonte"
        )

        municipio = st.selectbox(
            "Município",
            options=municipios_opcoes,
            index=None,
            placeholder="Selecione o município"
        )

        st.write("")

        # --------------------------------------------------
        # ESCOLHA DO MODO DE COORDENADAS
        # --------------------------------------------------
        modo_coordenadas = st.radio(
            "Escolha uma opção",
            ["Link do Google Maps", "Latitude e Longitude"],
            horizontal=True
        )

        latitude = None
        longitude = None

        # --------------------------------------------------
        # OPÇÃO 1 — LINK GOOGLE MAPS
        # --------------------------------------------------
        if modo_coordenadas == "Link do Google Maps":

            link_maps = st.text_input(
                "Link do Google Maps",
                placeholder="Ex: https://www.google.com/maps/@-13.7975,-47.4589,15z"
            )

            if link_maps:
                lat_tmp, lon_tmp = extrair_lat_long_google_maps(link_maps)

                if lat_tmp and lon_tmp:
                    latitude = lat_tmp
                    longitude = lon_tmp
                else:
                    st.warning("Não foi possível extrair latitude e longitude do link.")

        # --------------------------------------------------
        # OPÇÃO 2 — LATITUDE / LONGITUDE MANUAL
        # --------------------------------------------------
        else:
            col1, col2 = st.columns(2)

            latitude = col1.text_input(
                "Latitude",
                placeholder="-13.797500"
            )

            longitude = col2.text_input(
                "Longitude",
                placeholder="-47.458900"
            )

        st.write("")

        # --------------------------------------------------
        # BOTÃO SALVAR
        # --------------------------------------------------
        if st.button(
            "Salvar",
            icon=":material/save:",
            key="salvar_localidade_dialogo"
        ):

            # -----------------------------
            # VALIDAÇÕES
            # -----------------------------
            if not nome_localidade.strip():
                st.error("Informe o nome da localidade.")
                return

            if not municipio:
                st.error("Selecione o município.")
                return

            try:
                lat = float(latitude)
                lon = float(longitude)
            except (TypeError, ValueError):
                st.error("Latitude e longitude inválidas.")
                return

            if not (-90 <= lat <= 90):
                st.error("Latitude deve estar entre -90 e 90.")
                return

            if not (-180 <= lon <= 180):
                st.error("Longitude deve estar entre -180 e 180.")
                return

            nova_localidade = {
                "nome_localidade": nome_localidade.strip(),
                "municipio": municipio,
                "latitude": lat,
                "longitude": lon
            }

            localidades_atual = locais.get("localidades", [])
            localidades_atual.append(nova_localidade)

            col_projetos.update_one(
                {"_id": id_projeto_atual},
                {
                    "$set": {
                        "locais.localidades": localidades_atual
                    }
                }
            )

            st.success("Localidade / Comunidade cadastrada com sucesso!", icon=":material/check:")
            time.sleep(2)
            st.rerun()

    # =============================================================================
    # ABA — EXCLUIR
    # =============================================================================
    with abas[1]:

        localidades_cadastradas = locais.get("localidades", [])

        if not localidades_cadastradas:
            st.info("Não há localidades cadastradas.")
            return

        nomes_localidades = sorted(
            [
                l.get("nome_localidade", "")
                for l in localidades_cadastradas
                if l.get("nome_localidade")
            ],
            key=lambda x: x.lower()
        )

        localidade_para_excluir = st.selectbox(
            "Selecione a localidade",
            options=nomes_localidades,
            index=None,
            placeholder="Escolha uma localidade"
        )

        st.write("")

        if st.button(
            "Excluir",
            icon=":material/delete:",
            type="secondary",
            key="excluir_localidade_dialogo"
        ):

            if not localidade_para_excluir:
                st.error("Selecione uma localidade para excluir.")
                return

            novas_localidades = [
                l for l in localidades_cadastradas
                if l.get("nome_localidade") != localidade_para_excluir
            ]

            col_projetos.update_one(
                {"_id": id_projeto_atual},
                {
                    "$set": {
                        "locais.localidades": novas_localidades
                    }
                }
            )

            st.success("Localidade excluída com sucesso!", icon=":material/check:")
            time.sleep(3)
            st.rerun()



@st.dialog("Áreas Protegidas", width="medium")
def dialog_editar_areas_protegidas():

    st.write("")

    abas = st.tabs(["Cadastrar", "Excluir"])

    # =============================================================================
    # ABA — CADASTRAR
    # =============================================================================
    with abas[0]:

        # --------------------------------------------------
        # MUNICÍPIOS DISPONÍVEIS (Nome - UF)
        # --------------------------------------------------
        municipios_opcoes = sorted(
            [
                f"{m['nome_municipio']} - {sigla_por_codigo_uf.get(str(m['codigo_municipio'])[:2], '')}"
                for m in lista_municipios
            ],
            key=lambda x: x.lower()
        )

        nome_area_protegida = st.text_input(
            "Nome da área protegida",
            placeholder="Ex: Parque Nacional da Chapada dos Veadeiros"
        )

        municipios_selecionados = st.multiselect(
            "Municípios",
            options=municipios_opcoes,
            placeholder="Selecione os municípios"
        )

        st.write("")

        if st.button(
            "Salvar",
            icon=":material/save:",
            key="salvar_area_protegida"
        ):

            # -----------------------------
            # VALIDAÇÕES
            # -----------------------------
            if not nome_area_protegida.strip():
                st.error("Informe o nome da área protegida.")
                return

            if not municipios_selecionados:
                st.error("Selecione ao menos um município.")
                return

            nova_area = {
                "nome_area_protegida": nome_area_protegida.strip(),
                "municipios": municipios_selecionados,
            }

            areas_atual = locais.get("areas_protegidas", [])
            areas_atual.append(nova_area)

            col_projetos.update_one(
                {"_id": id_projeto_atual},
                {
                    "$set": {
                        "locais.areas_protegidas": areas_atual
                    }
                }
            )

            st.success("Área protegida cadastrada com sucesso!", icon=":material/check:")
            time.sleep(2)
            st.rerun()

    # =============================================================================
    # ABA — EXCLUIR
    # =============================================================================
    with abas[1]:

        areas_cadastradas = locais.get("areas_protegidas", [])

        if not areas_cadastradas:
            st.info("Não há áreas protegidas cadastradas.")
            return

        nomes_areas = sorted(
            [a["nome_area_protegida"] for a in areas_cadastradas],
            key=lambda x: x.lower()
        )

        area_para_excluir = st.selectbox(
            "Selecione a área protegida",
            options=nomes_areas,
            index=None,
            placeholder="Escolha uma área"
        )

        st.write("")

        if st.button(
            "Excluir",
            icon=":material/delete:",
            type="secondary",
            key="excluir_area_protegida"
        ):

            if not area_para_excluir:
                st.error("Selecione uma área protegida para excluir.")
                return

            novas_areas = [
                a for a in areas_cadastradas
                if a.get("nome_area_protegida") != area_para_excluir
            ]

            col_projetos.update_one(
                {"_id": id_projeto_atual},
                {
                    "$set": {
                        "locais.areas_protegidas": novas_areas
                    }
                }
            )

            st.success("Área protegida excluída com sucesso!", icon=":material/check:")
            time.sleep(3)
            st.rerun()
           
            
@st.dialog("Bacias Hidrográficas", width="medium")
def dialog_editar_bacias_hidrograficas():

    st.write("")

    abas = st.tabs(["Cadastrar", "Excluir"])

    # =============================================================================
    # ABA — CADASTRAR
    # =============================================================================
    with abas[0]:

        # --------------------------------------------------
        # MUNICÍPIOS DISPONÍVEIS (Nome - UF)
        # --------------------------------------------------
        municipios_opcoes = sorted(
            [
                f"{m['nome_municipio']} - {sigla_por_codigo_uf.get(str(m['codigo_municipio'])[:2], '')}"
                for m in lista_municipios
            ],
            key=lambda x: x.lower()
        )

        nome_bacia_hidrografica = st.text_input(
            "Nome da bacia hidrográfica",
            placeholder="Ex: Bacia do Rio Amazonas"
        )

        municipios_selecionados = st.multiselect(
            "Municípios",
            options=municipios_opcoes,
            placeholder="Selecione os municípios"
        )

        st.write("")

        if st.button(
            "Salvar",
            icon=":material/save:",
            key="salvar_area_protegida"
        ):

            # -----------------------------
            # VALIDAÇÕES
            # -----------------------------
            if not nome_bacia_hidrografica.strip():
                st.error("Informe o nome da área protegida.")
                return

            if not municipios_selecionados:
                st.error("Selecione ao menos um município.")
                return

            nova_area = {
                "nome_bacia_hidrografica": nome_bacia_hidrografica.strip(),
                "municipios": municipios_selecionados,
            }

            bacias_atual = locais.get("bacias_hidrograficas", [])
            bacias_atual.append(nova_area)

            col_projetos.update_one(
                {"_id": id_projeto_atual},
                {
                    "$set": {
                        "locais.bacias_hidrograficas": bacias_atual
                    }
                }
            )

            st.success("Bacia hidrográfica cadastrada com sucesso!", icon=":material/check:")
            time.sleep(2)
            st.rerun()

    # =============================================================================
    # ABA — EXCLUIR
    # =============================================================================
    with abas[1]:

        bacias_cadastradas = locais.get("bacias_hidrograficas", [])

        if not bacias_cadastradas:
            st.info("Não há bacias hidrográficas cadastradas.")
            return

        bacias_areas = sorted(
            [a["nome_bacia_hidrografica"] for a in bacias_cadastradas],
            key=lambda x: x.lower()
        )

        bacia_para_excluir = st.selectbox(
            "Selecione a bacia protegida",
            options=bacias_areas,
            index=None,
            placeholder="Escolha uma bacia"
        )

        st.write("")

        if st.button(
            "Excluir",
            icon=":material/delete:",
            type="secondary",
            key="excluir_bacia_hidrografica"
        ):

            if not bacia_para_excluir:
                st.error("Selecione uma bacia hidrográfica para excluir.")
                return

            novas_bacias = [
                b for b in bacias_cadastradas
                if b.get("nome_bacia_hidrografica") != bacia_para_excluir
            ]

            col_projetos.update_one(
                {"_id": id_projeto_atual},
                {
                    "$set": {
                        "locais.bacias_hidrograficas": novas_bacias
                    }
                }
            )

            st.success("Bacia hidrográfica excluída com sucesso!", icon=":material/check:")
            time.sleep(3)
            st.rerun()
       

@st.dialog("Mapas do Projeto", width="large")
def dialog_mapas():

    abas = st.tabs(
        [":material/add: Adicionar mapas", ":material/delete: Remover mapas"]
    )

    # =========================================================
    # ABA — ADICIONAR MAPAS
    # =========================================================
    with abas[0]:
        st.write('')
        st.write('**Selecione os arquivos de mapa**')

        arquivos = st.file_uploader(
            "Tamanho máximo: 25MB. Formatos de arquivo aceitos: jpg, png, pdf, jpeg, webp, docx",
            accept_multiple_files=True,
            type=["jpg", "png", "pdf", "jpeg", "webp", "docx"]
        )

        if arquivos and st.button(":material/save: Enviar arquivos"):

            # Spinner exibido enquanto os arquivos são enviados
            with st.spinner("Enviando arquivos..."):
                
                # Conecta ao Google Drive SOMENTE quando necessário
                servico = obter_servico_drive()

                # Obtém ou reutiliza a pasta do projeto
                pasta_projeto = obter_pasta_projeto(
                    servico,
                    projeto["codigo"],
                    projeto["sigla"]
                )

                # Obtém ou cria a pasta "Locais"
                pasta_locais = obter_pasta_locais(
                    servico,
                    pasta_projeto
                )

                novos = []

                # Loop de upload dos arquivos
                for arq in arquivos:
                    id_drive = enviar_arquivo_drive(
                        servico,
                        pasta_locais,
                        arq
                    )

                    novos.append({
                        "nome": arq.name,
                        "url": gerar_link_drive(id_drive)
                    })

                # Salva os links no MongoDB
                col_projetos.update_one(
                    {"_id": id_projeto_atual},
                    {"$push": {"locais.arquivos": {"$each": novos}}}
                )

            # Mensagem exibida após o spinner finalizar
            st.success("Arquivos cadastrados com sucesso!", icon=":material/check:")
            time.sleep(3)
            st.rerun()

    # =========================================================
    # ABA — REMOVER MAPAS
    # =========================================================
    with abas[1]:

        arquivos_bd = locais.get("arquivos", [])

        if not arquivos_bd:
            st.info("Nenhum mapa cadastrado.")
            return

        # Lista apenas os nomes dos mapas
        nomes_mapas = sorted(
            [a["nome"] for a in arquivos_bd],
            key=lambda x: x.lower()
        )

        mapa_selecionado = st.selectbox(
            "Selecione o mapa para remover",
            options=nomes_mapas,
            index=None,
            placeholder="Escolha um mapa"
        )

        st.write("")

        if st.button(
            "Remover arquivo",
            icon=":material/delete:",
        ):

            if not mapa_selecionado:
                st.error("Selecione um mapa para remover.")
                return

            # Spinner para a remoção (mesmo sendo rápida)
            with st.spinner("Removendo mapa..."):
                col_projetos.update_one(
                    {"_id": id_projeto_atual},
                    {
                        "$pull": {
                            "locais.arquivos": {
                                "nome": mapa_selecionado
                            }
                        }
                    }
                )

            st.success("Arquivo removido com sucesso!", icon=":material/check:")
            time.sleep(3)
            st.rerun()









###########################################################################################################
# INTERFACE PRINCIPAL DA PÁGINA
###########################################################################################################



# Logo do sidebar
st.logo("images/logo_fundo_ecos.png", size='large')

# Título da página e identificação
col_titulo, col_identificacao = st.columns([3, 2])

with col_titulo:
    st.header("Locais")

with col_identificacao:
    st.markdown(
        f"<div style='text-align: right; margin-top: 30px;'>{df_projeto['codigo'].values[0]} - {df_projeto['sigla'].values[0]}</div>",
        unsafe_allow_html=True
    )


st.write('')


aba_cadastro, aba_mapas = st.tabs(
    ["Cadastro", "Mapa"]
)


with aba_cadastro:

    st.write('')

    # -------------------------------------------------------------------------------
    # SEÇÃO — OBSERVAÇÕES SOBRE AS LOCALIDADES
    # -------------------------------------------------------------------------------

    observacoes_regioes = locais.get("observacoes_regioes", "") or ""

    # Controla se a seção está em modo de visualização ou de edição
    if "editando_observacoes_regioes" not in st.session_state:
        st.session_state.editando_observacoes_regioes = False

    with st.container(border=True):

        col_botao, col_titulo = st.columns([1, 60])

        with col_botao:
            # O botão de editar só aparece no modo de visualização
            if not st.session_state.editando_observacoes_regioes:
                if st.button(
                    "",
                    icon=":material/edit:",
                    key="editar_observacoes_regioes",
                    type="tertiary"
                ):
                    st.session_state.editando_observacoes_regioes = True
                    st.rerun()

        with col_titulo:
            st.markdown("#### Observações")

            # ---------------------------------------------
            # MODO DE EDIÇÃO
            # ---------------------------------------------
            if st.session_state.editando_observacoes_regioes:

                texto_observacoes = st.text_area(
                    "Observações sobre as localidades",
                    value=observacoes_regioes,
                    height=150,
                    placeholder="Escreva aqui observações sobre as localidades do projeto",
                    label_visibility="collapsed",
                    key="text_area_observacoes_regioes"
                )
                with st.container(horizontal=True, horizontal_alignment="left"):

                    
                    if st.button(
                        "Salvar",
                        icon=":material/save:",
                        type="primary",
                        key="salvar_observacoes_regioes"
                    ):
                        col_projetos.update_one(
                            {"_id": id_projeto_atual},
                            {
                                "$set": {
                                    "locais.observacoes_regioes": texto_observacoes.strip()
                                }
                            }
                        )

                        st.session_state.editando_observacoes_regioes = False
                        st.success("Observações salvas com sucesso!", icon=":material/check:")
                        time.sleep(2)
                        st.rerun()

                    
                    if st.button(
                        "Cancelar",
                        type="secondary",
                        key="cancelar_observacoes_regioes"
                    ):
                        st.session_state.editando_observacoes_regioes = False
                        st.rerun()

            # ---------------------------------------------
            # MODO DE VISUALIZAÇÃO (padrão)
            # ---------------------------------------------
            else:
                if observacoes_regioes.strip():
                    # Preserva as quebras de linha no markdown
                    st.markdown(observacoes_regioes.replace("\n", "  \n"))
                else:
                    st.caption("Nenhuma observação cadastrada para este projeto.")

    st.write('')

    col1, col2 = st.columns(2)


    with col1:

        with st.container(border=True):

            # -------------------------------------------------------------------------------
            # SEÇÃO — ESTADOS
            # -------------------------------------------------------------------------------

            col_botao, col_titulo = st.columns([1, 30])

            with col_botao:

                if st.button(
                    "",
                    icon=":material/edit:",
                    key="editar_estados",
                    type="tertiary"
                ):
                    dialog_editar_estados()

            with col_titulo:


                st.markdown("#### Estados")

                # --------------------------------------------------
                # TABELA DE ESTADOS CADASTRADOS
                # --------------------------------------------------
                estados_cadastrados = locais.get("estados", [])

                if not estados_cadastrados:
                    st.caption("Nenhum estado cadastrado para este projeto.")
                else:
                    df_estados = pd.DataFrame(estados_cadastrados)

                    for estado in df_estados["nome_estado"].sort_values():
                        st.write(f"{estado}")





        # -------------------------------------------------------------------------------
        # SEÇÃO — LOCALIDADES
        # -------------------------------------------------------------------------------

        with st.container(border=True):

            col_botao, col_titulo = st.columns([1, 30])

            with col_botao:
                if st.button(
                    "",
                    icon=":material/edit:",
                    key="editar_localidades",
                    type="tertiary"
                ):
                    dialog_editar_localidades()

            with col_titulo:
                st.markdown("#### Localidades e Comunidades")

                localidades_cadastradas = locais.get("localidades", [])

                if not localidades_cadastradas:
                    st.caption("Nenhuma localidade cadastrada para este projeto.")
                else:
                    for loc in sorted(
                        localidades_cadastradas,
                        key=lambda x: x.get("nome_localidade", "").lower()
                    ):
                        st.write(
                            f"**{loc.get('nome_localidade')}** - {loc.get('municipio')}"
                        )




        # -------------------------------------------------------------------------------
        # SEÇÃO - BACIAS HIDROGRÁFICAS
        # -------------------------------------------------------------------------------

        with st.container(border=True):

            col_botao, col_titulo = st.columns([1, 30])

            with col_botao:
                if st.button(
                    "",
                    icon=":material/edit:",
                    key="editar_bacia_hidrografica",
                    type="tertiary"
                ):
                    dialog_editar_bacias_hidrograficas()

            with col_titulo:
                st.markdown("#### Bacias hidrográficas")

                bacias_cadastradas = locais.get("bacias_hidrograficas", [])

                if not bacias_cadastradas:
                    st.caption("Nenhuma bacia hidrográfica cadastrada para este projeto.")
                else:
                    for bacia in sorted(
                        bacias_cadastradas,
                        key=lambda x: x.get("nome_bacia_hidrografica", "").lower()
                    ):
                        st.write(f"**{bacia.get('nome_bacia_hidrografica')}** - {', '.join(bacia.get('municipios', []))}")
                        







    with col2:



        # -------------------------------------------------------------------------------
        # SEÇÃO — MUNICÍPIOS
        # -------------------------------------------------------------------------------

        with st.container(border=True):

            col_botao, col_titulo = st.columns([1, 30])

            with col_botao:
                if st.button(
                    "",
                    icon=":material/edit:",
                    key="editar_municipios",
                    type="tertiary"
                ):
                    dialog_editar_municipios()

            with col_titulo:
                st.markdown("#### Municípios")

                municipios_cadastrados = locais.get("municipios", [])

                if not municipios_cadastrados:
                    st.caption("Nenhum município cadastrado para este projeto.")
                else:
                    for municipio in sorted(
                        [m["nome_municipio"] for m in municipios_cadastrados],
                        key=lambda x: x.lower()
                    ):
                        st.write(municipio)




        # -------------------------------------------------------------------------------
        # SEÇÃO - ÁREAS PROTEGIDAS
        # -------------------------------------------------------------------------------

        with st.container(border=True):

            col_botao, col_titulo = st.columns([1, 30])

            with col_botao:
                if st.button(
                    "",
                    icon=":material/edit:",
                    key="editar_areas_protegidas",
                    type="tertiary"
                ):
                    dialog_editar_areas_protegidas()

            with col_titulo:
                st.markdown("#### Áreas protegidas")

                areas_cadastradas = locais.get("areas_protegidas", [])

                if not areas_cadastradas:
                    st.caption("Nenhuma área protegida cadastrada para este projeto.")
                else:
                    for area in sorted(
                        areas_cadastradas,
                        key=lambda x: x.get("nome_area_protegida", "").lower()
                    ):
                        st.write(f"**{area.get('nome_area_protegida')}** - {', '.join(area.get('municipios', []))}")
                        





        # -------------------------------------------------------------------------------
        # SEÇÃO — MAPAS
        # -------------------------------------------------------------------------------
        with st.container(border=True):
            
            col_btn, col_title = st.columns([1, 30])

            with col_btn:
                if st.button("", icon=":material/edit:", type="tertiary"):
                    dialog_mapas()

            with col_title:
                st.markdown("#### Mapas")

                arquivos = locais.get("arquivos", [])

                if not arquivos:
                    st.caption("Nenhum mapa cadastrado para este projeto.")
                else:
                    for arq in arquivos:
                        st.markdown(f"[{arq['nome']}]({arq['url']})")
                        
        





# ABAS - MAPAS
with aba_mapas:
    st.write('')

    st.write("**Mapa de Localidades e Comunidades**")

    # Garantir que há dados
    if df_projeto.empty:
        st.info("Nenhum dado de projeto disponível.")

    else:
        projeto = df_projeto.iloc[0]
        
        # ------------------------------------------------------------------
        # BUSCAR NOME DA ORGANIZAÇÃO
        # ------------------------------------------------------------------

        organizacao_id = projeto.get("id_organizacao")

        nome_organizacao = None

        if organizacao_id:
            org_doc = col_organizacoes.find_one(
                {"_id": organizacao_id},   # ou {"id": organizacao_id} dependendo da sua estrutura
                {"sigla_organizacao": 1}
            )
            
            if org_doc:
                nome_organizacao = org_doc.get("sigla_organizacao")

        locais = projeto.get("locais", {})
        localidades = locais.get("localidades", [])

        pontos_mapa = []

        for local in localidades:
            lat = local.get("latitude")
            lon = local.get("longitude")

            if lat is None or lon is None:
                continue

            pontos_mapa.append({
                "codigo": projeto.get("codigo"),
                "sigla": projeto.get("sigla"),
                "nome_projeto": projeto.get("nome_do_projeto"),
                "organizacao": nome_organizacao,
                "municipio": local.get("municipio"),
                "localidade": local.get("nome_localidade"),
                "latitude": lat,
                "longitude": lon
            })

        if not pontos_mapa:
            st.info("Este projeto não possui localidades com coordenadas cadastradas.")
        else:
            df_mapa = pd.DataFrame(pontos_mapa)

            # Centraliza o mapa
            centro_lat = df_mapa["latitude"].mean()
            centro_lon = df_mapa["longitude"].mean()

            mapa = folium.Map(
                location=[centro_lat, centro_lon],
                zoom_start=6,
                tiles="OpenStreetMap"
            )

            # Adiciona os marcadores
            for _, row in df_mapa.iterrows():

                popup_html = f"""
                <div style="width:300px">
                    <b>Organização:</b> {row['organizacao']}<br>
                    <b>Sigla:</b> {row['sigla']}<br>
                    <b>Código:</b> {row['codigo']}<br>
                    <b>Projeto:</b> {row['nome_projeto']}<br>
                    <b>Município:</b> {row['municipio']}<br>
                    <b>Localidade:</b> {row['localidade']}
                </div>
                """

                folium.Marker(
                    location=[row["latitude"], row["longitude"]],
                    popup=folium.Popup(popup_html, max_width=500),
                    icon=folium.Icon(
                        color="red",
                        prefix="fa"
                    ),
                ).add_to(mapa)

            # Renderiza o mapa ocupando toda a largura
            st_folium(mapa, width="100%", height=600, returned_objects=[])





