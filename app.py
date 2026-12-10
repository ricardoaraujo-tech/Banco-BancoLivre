import json
import os
import atexit
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date, datetime
from collections import defaultdict
from typing import List, Optional
from flask import Flask, redirect, render_template, request, url_for
app = Flask(__name__)
CAMINHO_ARQUIVO_DADOS = 'data/dados_bancarios.json'
ARQUIVO_CONTAS_APAGADAS = 'data/contas_apagadas.json'
historico_contas_apagadas = []

def limpar_cpf(cpf: str) -> str:
    return ''.join(filter(str.isdigit, str(cpf)))

def formatar_cpf(cpf: str) -> str:
    digitos = limpar_cpf(cpf)
    if len(digitos) == 11:
        return f'{digitos[:3]}.{digitos[3:6]}.{digitos[6:9]}-{digitos[9:]}'
    return str(cpf)

# verificador de CPF.
def validar_cpf(cpf):
    cpf_limpo = limpar_cpf(cpf)

    if len(cpf_limpo) != 11 or cpf_limpo == cpf_limpo[0] * 11:
        return False

    soma = 0
    for i in range(9):
        soma += int(cpf_limpo[i]) * (10 - i)
    digito1 = (soma * 10 % 11) % 10

    if digito1 != int(cpf_limpo[9]):
        return False

    soma = 0
    for i in range(10):
        soma += int(cpf_limpo[i]) * (11 - i)
    digito2 = (soma * 10 % 11) % 10
    
    if digito2 != int(cpf_limpo[10]):
        return False
        
    return True

@dataclass
class Transacao:
    tipo: str
    valor: float
    data: str

    @classmethod
    def de_dicionario(cls, dados: dict) -> 'Transacao':
        return cls(
            tipo = str(dados.get('tipo', '')),
            valor = float(dados.get('valor', 0.0)),
            data = str(dados.get('data', ''))
        )

    def para_dicionario(self) -> dict:
        return {
            'tipo': self.tipo,
            'valor': round(self.valor, 2),
            'data': self.data
        }

# Classe que representa uma agência e os clientes vinculados a ela.
@dataclass
class Agencia:
    numero: str
    nome: str
    endereco: str
    clientes: List['Cliente'] = field(default_factory=list)

    def adicionar_cliente(self, cliente: 'Cliente') -> None:
        if cliente not in self.clientes:
            self.clientes.append(cliente)

    def adicionar_cliente_por_cpf(
        self,
        cpf: str,
        clientes_disponiveis: List['Cliente']
    ) -> bool:
        cpf_limpo = limpar_cpf(cpf)
        cliente = next(
            (c for c in clientes_disponiveis if limpar_cpf(c.cpf) == cpf_limpo),
            None
        )
        if cliente is None:
            return False
        self.adicionar_cliente(cliente)
        return True

    def get_clientes(self) -> List['Cliente']:
        return self.clientes

    @classmethod
    def de_dicionario(cls, dados_agencia: dict) -> 'Agencia':
        agencia = cls(
            numero=str(dados_agencia.get('numero', '')),
            nome=dados_agencia.get('nome', ''),
            endereco=dados_agencia.get('endereco', '')
        )
        for dados_cliente in dados_agencia.get('clientes', []):
            if isinstance(dados_cliente, dict):
                cliente = Cliente.de_dicionario(dados_cliente, agencia = agencia)
                agencia.adicionar_cliente(cliente)
        return agencia


    def para_dicionario(self) -> dict:
        return {
            'numero': self.numero,
            'nome': self.nome,
            'endereco': self.endereco,
            'clientes': [cliente.para_dicionario() for cliente in self.clientes]
        }


# Classe que guarda os dados pessoais e as contas de cada cliente.
@dataclass
class Cliente:
    nome: str
    cpf: str
    telefone: str
    email: str
    contas: List['Conta'] = field(default_factory=list)

    def atualizar_cadastro(
        self,
        nome: str,
        telefone: str,
        email: str
    ) -> None:
        self.nome = nome
        self.telefone = telefone
        self.email = email

    def adicionar_conta(self, conta: 'Conta') -> None:
        if conta not in self.contas:
            self.contas.append(conta)

    def remover_conta(self, numero_conta: str) -> bool:
        for conta in self.contas:
            if conta.numero == numero_conta:
                self.contas.remove(conta)
                return True
        return False

    def get_contas(self) -> List['Conta']:
        return self.contas

    @classmethod
    def de_dicionario(cls, dados_cliente: dict, agencia: Optional['Agencia'] = None) -> 'Cliente':
        cpf = str(dados_cliente.get('cpf', ''))
        cliente = cls(
            nome = dados_cliente.get('nome', ''),
            cpf = cpf,
            telefone = dados_cliente.get('telefone', ''),
            email = dados_cliente.get('email', dados_cliente.get('endereco', ''))
        )
        for dados_conta in dados_cliente.get('contas', []):
            conta = Conta.de_dicionario(
            dados_conta,
            agencia = agencia,
            cpf_titular = cpf
            )
            cliente.adicionar_conta(conta)
        return cliente
        
        
    def para_dicionario(self) -> dict:
        return {
            'nome': self.nome,
            'cpf': self.cpf,
            'telefone': self.telefone,
            'email': self.email,
            'contas': [conta.para_dicionario() for conta in self.contas]
        }

# Classe que define as operações comuns a todos os tipos de conta.
@dataclass
class Conta(ABC):
    numero: str
    saldo: float = 0.0
    agencia: Optional['Agencia'] = field(default=None, repr=False)
    cpf_titular: str = ''
    transacoes: List[Transacao] = field(default_factory=list)

    @property
    def num_agencia(self) -> str:
        return self.agencia.numero if self.agencia else ''

    @abstractmethod
    def get_tipo(self) -> str:
        pass

    @abstractmethod
    def sacar(self, valor: float) -> bool:
        pass

    def depositar(self, valor: float) -> None:
        if valor <= 0:
            raise ValueError('O valor do depósito deve ser maior que zero.')
        self.saldo = round(self.saldo + valor, 2)
        self.transacoes.append(
            Transacao(tipo = 'DEPOSITO', valor = valor, data = date.today().isoformat())
        )

    def get_saldo(self) -> float:
        return self.saldo

    @classmethod
    def de_dicionario(cls, dados_conta: dict, agencia: Optional['Agencia'] = None, cpf_titular: str = '') -> 'Conta':
        tipo = str(dados_conta.get('tipo', '')).lower()
        transacoes = [
            Transacao.de_dicionario(item)
            for item in dados_conta.get('transacoes', [])
        ]
        if tipo in ('contacorrente', 'corrente'):
            return ContaCorrente(
                numero = str(dados_conta.get('numero', '')),
                saldo = float(dados_conta.get('saldo', 0.0)),
                agencia = agencia,
                cpf_titular = cpf_titular,
                transacoes = transacoes,
                limite_cheque_especial = float(dados_conta.get('limiteChequeEspecial', 0.0)),
                tarifa_mensal = float(dados_conta.get('tarifaMensal', 0.0)),
                chaves_pix = list(dados_conta.get('chavesPix', []))
            )
        return ContaPoupanca(
            numero = str(dados_conta.get('numero', '')),
            saldo = float(dados_conta.get('saldo', 0.0)),
            agencia = agencia,
            cpf_titular = cpf_titular,
            transacoes = transacoes,
            taxa_rendimento = float(dados_conta.get('taxaRendimento', 0.005))
        )

    def para_dicionario(self) -> dict:
        return {
            'tipo': self.get_tipo(),
            'numero': self.numero,
            'saldo': round(self.saldo, 2),
            'agencia': self.num_agencia,
            'transacoes': [t.para_dicionario() for t in self.transacoes]
        }
    
# Tipos específicos de conta.
@dataclass
class ContaCorrente(Conta):
    limite_cheque_especial: float = 0.0
    tarifa_mensal: float = 0.0
    chaves_pix: List[str] = field(default_factory=list)

    def get_tipo(self) -> str:
        return 'ContaCorrente'

    def sacar(self, valor: float) -> bool:
        if valor <= 0 or valor > (self.saldo + self.limite_cheque_especial):
            return False
        self.saldo = round(self.saldo - valor, 2)
        self.transacoes.append(
            Transacao(tipo = 'SAQUE', valor = valor, data = date.today().isoformat())
        )
        return True

    def cobrar_tarifa_mensal(self) -> None:
        if self.tarifa_mensal > 0:
            self.saldo = round(self.saldo - self.tarifa_mensal, 2)
            self.transacoes.append(
                Transacao(tipo = 'TARIFA_MENSAL', valor = self.tarifa_mensal, data = date.today().isoformat())
            )

    def emitir_extrato(self) -> List[Transacao]:
        return list(self.transacoes)

    def cadastrar_chave_pix(self, chave: str) -> bool:
        chave_limpa = chave.strip()
        if not chave_limpa or chave_limpa in self.chaves_pix:
            return False
        self.chaves_pix.append(chave_limpa)
        return True

    def para_dicionario(self) -> dict:
        return {
            'tipo': self.get_tipo(),
            'numero': self.numero,
            'saldo': round(self.saldo, 2),
            'agencia': self.num_agencia,
            'limiteChequeEspecial': round(self.limite_cheque_especial, 2),
            'tarifaMensal': round(self.tarifa_mensal, 2),
            'chavesPix': list(self.chaves_pix),
            'transacoes': [t.para_dicionario() for t in self.transacoes]
        }

@dataclass
class ContaPoupanca(Conta):
    taxa_rendimento: float = 0.005

    def get_tipo(self) -> str:
        return 'ContaPoupanca'

    def sacar(self, valor: float) -> bool:
        if valor <= 0 or valor > self.saldo:
            return False
        self.saldo = round(self.saldo - valor, 2)
        self.transacoes.append(
            Transacao(tipo = 'SAQUE', valor = valor, data = date.today().isoformat())
        )
        return True

    def aplicar_rendimento(self) -> float:
        if self.saldo <= 0:
            return 0.0
        rendimento = round(self.saldo * self.taxa_rendimento, 2)
        self.saldo = round(self.saldo + rendimento, 2)
        self.transacoes.append(
            Transacao(tipo = 'RENDIMENTO', valor = rendimento, data = date.today().isoformat())
        )
        return rendimento

    def consultar_projecao_rendimento(self, meses: int) -> float:
        if meses < 0:
            raise ValueError('O número de meses deve ser maior ou igual a zero.')
        return round(self.saldo * ((1 + self.taxa_rendimento) ** meses), 2)

    def resgate_total(self) -> float:
        valor_resgatado = self.saldo
        if valor_resgatado > 0:
            self.saldo = 0.0
            self.transacoes.append(
                Transacao(tipo = 'SAQUE', valor = valor_resgatado, data = date.today().isoformat())
            )
        return valor_resgatado

    def para_dicionario(self) -> dict:
        return {
            'tipo': self.get_tipo(),
            'numero': self.numero,
            'saldo': round(self.saldo, 2),
            'agencia': self.num_agencia,
            'taxaRendimento': self.taxa_rendimento,
            'transacoes': [t.para_dicionario() for t in self.transacoes]
        }

def converter_data_transacao(data_transacao: str) -> date:
    try:
        return datetime.fromisoformat(data_transacao).date()
    except (TypeError, ValueError):
        try:
            return date.fromisoformat(str(data_transacao)[:10])
        except (TypeError, ValueError):
            return date.min


#Filtra as transações por tipo e por data.
def filtrar_transacoes(
    contas: List['Conta'],
    data_inicio: Optional[date] = None,
    data_fim: Optional[date] = None,
    tipo: Optional[str] = None
) -> List[Transacao]:
    transacoes_filtradas = []

    for conta in contas:
        for transacao in conta.transacoes:
            data_transacao = converter_data_transacao(transacao.data)

            if data_inicio and data_transacao < data_inicio:
                continue
            if data_fim and data_transacao > data_fim:
                continue
            if tipo and transacao.tipo != tipo:
                continue

            transacoes_filtradas.append(transacao)

    return sorted(
        transacoes_filtradas,
        key=lambda transacao: converter_data_transacao(transacao.data)
    )


#Agrupa os valores das transações por tipo para os graficos.
def resumir_transacoes_por_tipo(transacoes: List[Transacao]) -> dict:
    resumo = defaultdict(float)

    for transacao in transacoes:
        resumo[transacao.tipo] += transacao.valor

    return {
        tipo: round(valor, 2)
        for tipo, valor in resumo.items()
    }


#Monta o histórico de saldo de uma conta a partir das suas transações.
def montar_historico_saldo(
    conta: 'Conta',
    data_inicio: Optional[date] = None,
    data_fim: Optional[date] = None,
) -> List[dict]:
    saldo_historico = 0.0
    historico = []

    transacoes_ordenadas = sorted(
        conta.transacoes,
        key=lambda transacao: converter_data_transacao(transacao.data)
    )

    for transacao in transacoes_ordenadas:
        if transacao.tipo in ('DEPOSITO', 'RENDIMENTO', 'PIX_RECEBIDO'):
            saldo_historico += transacao.valor
        elif transacao.tipo in ('SAQUE', 'TARIFA_MENSAL', 'PIX_ENVIADO', "PAGAMENTO"):
            saldo_historico -= transacao.valor

        data_dt = converter_data_transacao(transacao.data)
        if data_inicio and data_dt < data_inicio:
            continue
        if data_fim and data_dt > data_fim:
            continue

        historico.append({
            'data': transacao.data,
            'saldo': round(saldo_historico, 2)
        })

    #Quando ainda não existem transações, o saldo atual também pode ser exibido.
    if not historico and conta.saldo != 0:
        historico.append({
            'data': date.today().isoformat(),
            'saldo': round(conta.saldo, 2)
        })

    return historico


# Calcula uma regressão linear simples sobre a evolução dos saldos.
def calcular_regressao_linear(saldos: List[float]) -> Optional[dict]:
    if len(saldos) < 2:
        return None

    total_de_saldos = len(saldos)

    media_dos_periodos = (total_de_saldos - 1) / 2
    media_dos_saldos = sum(saldos) / total_de_saldos

    numerador = sum(
        (
            periodo - media_dos_periodos
        ) * (
            saldo - media_dos_saldos
        )
        for periodo, saldo
        in enumerate(saldos)
    )

    denominador = sum(
        (
            periodo - media_dos_periodos
        ) ** 2
        for periodo in range(total_de_saldos)
    )

    if denominador == 0:
        return None

    inclinacao = numerador / denominador
    saldo_inicial = media_dos_saldos - (
        inclinacao * media_dos_periodos
    )

    linha_de_tendencia = [
        round(
            saldo_inicial + (
                inclinacao * periodo
            ),
            2
        )
        for periodo in range(total_de_saldos)
    ]

    if inclinacao > 0:
        descricao = 'Tendência de crescimento do saldo.'
    elif inclinacao < 0:
        descricao = 'Tendência de redução do saldo.'
    else:
        descricao = 'Tendência de estabilidade do saldo.'

    return {
        'inclinacao': round(inclinacao, 4),
        'intercepto': round(saldo_inicial, 2),
        'linha_tendencia': linha_de_tendencia,
        'descricao': descricao
    }
# Reúne as agências (e, por hierarquia, clientes e contas) carregadas do JSON.
@dataclass
class DadosBancarios:
    agencias: List[Agencia] = field(default_factory=list)

    @property
    def clientes(self) -> List[Cliente]:
        return [
            cliente
            for agencia in self.agencias
            for cliente in agencia.get_clientes()
        ]

    @property
    def contas(self) -> List[Conta]:
        return [
            conta
            for cliente in self.clientes
            for conta in cliente.get_contas()
        ]

    def buscar_agencia(self, numero: str) -> Optional[Agencia]:
        return next((ag for ag in self.agencias if ag.numero == numero), None)

    def buscar_agencia_do_cliente(self, cpf: str) -> Optional[Agencia]:
        cpf_limpo = limpar_cpf(cpf)
        for agencia in self.agencias:
            if any(limpar_cpf(c.cpf) == cpf_limpo for c in agencia.get_clientes()):
                return agencia
        return None

    def buscar_cliente(self, cpf: str) -> Optional[Cliente]:
        cpf_limpo = limpar_cpf(cpf)
        return next(
            (c for c in self.clientes if limpar_cpf(c.cpf) == cpf_limpo),
            None
        )

    def buscar_conta(self, numero: str) -> Optional[Conta]:
        return next((c for c in self.contas if c.numero == numero), None)

    @classmethod
    def de_lista(cls, dados_agencias: list) -> 'DadosBancarios':
        agencias = [Agencia.de_dicionario(item) for item in dados_agencias]
        if not agencias:
            agencias = [Agencia('0001', 'Agência Centro', 'Avenida Brasil, 112')]
        return cls(agencias=agencias)

    def para_lista(self) -> list:
        return [agencia.para_dicionario() for agencia in self.agencias]


@dataclass
class Dashboard:
    num_clientes: int
    num_contas: int
    saldo_total: float
    saldo_medio: float
    maior_conta: Optional[Conta]
    menor_conta: Optional[Conta]

@dataclass
class Relatorio:
    dados_bancarios: DadosBancarios

    def distribuicao_patrimonio_cliente(self, cpf: str) -> Optional[dict]:
        cliente = self.dados_bancarios.buscar_cliente(cpf)
        if not cliente:
            return None

        labels = []
        valores = []
        for conta in cliente.get_contas():
            tipo_legivel = ('Conta Corrente' if isinstance(conta, ContaCorrente) else 'Conta Poupança')
            labels.append(f'{tipo_legivel} ({conta.numero})')
            valores.append(round(max(conta.get_saldo(), 0.0), 2))

        return {
            'cliente_nome': cliente.nome,
            'cliente_cpf': cliente.cpf,
            'labels': labels,
            'valores': valores,
            'patrimonio_total': round(sum(c.saldo for c in cliente.get_contas()), 2)
        }

    def movimentacao_mensal(
        self,
        contas: Optional[List[Conta]] = None,
        data_inicio: Optional[date] = None,
        data_fim: Optional[date] = None
    ) -> dict:
        contas_alvo = contas if contas is not None else self.dados_bancarios.contas
        transacoes = filtrar_transacoes(contas_alvo, data_inicio = data_inicio, data_fim = data_fim)

        entradas_por_mes = defaultdict(float)
        saidas_por_mes = defaultdict(float)
        meses_encontrados = set()

        for transacao in transacoes:
            mes = str(transacao.data)[:7]
            if len(mes) != 7:
                continue
            meses_encontrados.add(mes)
            if transacao.tipo in ('DEPOSITO', 'RENDIMENTO', 'PIX_RECEBIDO'):
                entradas_por_mes[mes] += transacao.valor
            elif transacao.tipo in ('SAQUE', 'TARIFA_MENSAL', 'PIX_ENVIADO', "PAGAMENTO"):
                saidas_por_mes[mes] += transacao.valor

        meses = sorted(meses_encontrados)
        return {
            'meses': meses,
            'entradas': [round(entradas_por_mes[m], 2) for m in meses],
            'saidas': [round(saidas_por_mes[m], 2) for m in meses],
            'resumo_tipos': resumir_transacoes_por_tipo(transacoes)
        }

    def evolucao_e_tendencia_conta(
        self,
        numero_conta: str,
        data_inicio: Optional[date] = None,
        data_fim: Optional[date] = None
) -> Optional[dict]:

        conta = self.dados_bancarios.buscar_conta(numero_conta)
        if not conta:
            return None

        historico = montar_historico_saldo(conta, data_inicio = data_inicio, data_fim = data_fim)
        datas = [item['data'] for item in historico]
        saldos = [item['saldo'] for item in historico]
        regressao = calcular_regressao_linear(saldos)

        return {
            'numero_conta': conta.numero,
            'tipo_conta': conta.get_tipo(),
            'saldo_atual': round(conta.saldo, 2),
            'datas': datas,
            'saldos': saldos,
            'regressao': regressao
        }
    
# Lê o arquivo JSON e transforma os registros em objetos Python.
def carregar_dados() -> DadosBancarios:
    if os.path.exists(CAMINHO_ARQUIVO_DADOS):
        with open(CAMINHO_ARQUIVO_DADOS, 'r', encoding='utf-8') as arquivo_dados:
            dados_json = json.load(arquivo_dados)
            if isinstance(dados_json, list):
                return DadosBancarios.de_lista(dados_json)

    return DadosBancarios(
        agencias=[Agencia(
            numero='0001',
            nome='Agência Centro',
            endereco='Avenida Brasil, 112'
        )]
    )


# Converte os objetos para dicionários e grava tudo no arquivo JSON.
def salvar_dados(dados_bancarios: DadosBancarios) -> None:
    os.makedirs(os.path.dirname(CAMINHO_ARQUIVO_DADOS), exist_ok=True)
    with open(CAMINHO_ARQUIVO_DADOS, 'w', encoding='utf-8') as arquivo_dados:
        json.dump(
            dados_bancarios.para_lista(),
            arquivo_dados,
            indent=2,
            ensure_ascii=False
        )


banco_em_memoria = carregar_dados()

# Salva o estado atual após as requisições que alterarem os dados do banco.
def persistir_dados() -> None:
    salvar_dados(banco_em_memoria)


# Garante que alterações feitas pela aplicação sejam persistidas automaticamente.
@app.after_request
def salvar_dados_automaticamente(resposta):
    persistir_dados()
    return resposta




def salvar_ao_encerrar():
    if os.environ.get('WERKZEUG_RUN_MAIN') == 'true':
        print('Salvando dados antes de encerrar o servidor...')
        salvar_dados(banco_em_memoria)

def gravar_conta_apagada(conta):
    os.makedirs(os.path.dirname(ARQUIVO_CONTAS_APAGADAS), exist_ok=True)
    registro = {
        'encerrada_em': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'conta': conta.numero,
        'tipo': conta.get_tipo(),
        'agencia': conta.num_agencia,
        'cpf': conta.cpf_titular,
        'saldo': conta.saldo,
        'transacoes': [t.para_dicionario() for t in conta.transacoes]
    }
    historico_contas_apagadas.append(registro)
    with open(ARQUIVO_CONTAS_APAGADAS, 'w', encoding='utf-8') as arq:
        json.dump(historico_contas_apagadas, arq, indent=2, ensure_ascii=False)
    
atexit.register(salvar_ao_encerrar)


# Página inicial: calcula os indicadores e aplica o filtro de busca.
@app.route('/')
def index():
    lista_clientes = banco_em_memoria.clientes
    lista_agencias = banco_em_memoria.agencias
    lista_contas = banco_em_memoria.contas
    termo_busca = request.args.get('busca', '').lower().strip()
    termo_busca_numeros = limpar_cpf(termo_busca)
    mensagem_erro = request.args.get('erro', '')

    if termo_busca:
        lista_clientes = [
            cliente for cliente in lista_clientes
            if termo_busca in cliente.nome.lower()
            or termo_busca in cliente.cpf
            or (termo_busca_numeros and termo_busca_numeros in limpar_cpf(cliente.cpf))
        ]
        cpfs_buscados = {limpar_cpf(cliente.cpf) for cliente in lista_clientes}
        contas_filtradas = [
            conta for conta in lista_contas
            if termo_busca in str(conta.numero)
            or termo_busca in conta.cpf_titular
            or (termo_busca_numeros and termo_busca_numeros in limpar_cpf(conta.cpf_titular))
            or limpar_cpf(conta.cpf_titular) in cpfs_buscados
        ]
    else:
        contas_filtradas = lista_contas

    quantidade_clientes = len(banco_em_memoria.clientes)
    quantidade_contas = len(banco_em_memoria.contas)
    saldo_total = sum(conta.saldo for conta in banco_em_memoria.contas)
    saldo_medio = (
        saldo_total / quantidade_contas
        if quantidade_contas > 0
        else 0.0
    )

    if banco_em_memoria.contas:
        conta_com_maior_saldo = max(
            banco_em_memoria.contas,
            key=lambda conta: conta.saldo
        )
        conta_com_menor_saldo = min(
            banco_em_memoria.contas,
            key=lambda conta: conta.saldo
        )
    else:
        conta_com_maior_saldo = None
        conta_com_menor_saldo = None

    dashboard = Dashboard(
        num_clientes=quantidade_clientes,
        num_contas=quantidade_contas,
        saldo_total=saldo_total,
        saldo_medio=saldo_medio,
        maior_conta=conta_com_maior_saldo,
        menor_conta=conta_com_menor_saldo
    )
    return render_template(
        'index.html',
        clientes=lista_clientes,
        agencias=lista_agencias,
        contas_ativas=contas_filtradas,
        contas_encerradas=historico_contas_apagadas,
        dashboard=dashboard,
        termo_busca=termo_busca,
        erro=mensagem_erro
    )


# Recebe os dados do formulário e cadastra um novo cliente.
@app.route('/cadastrar_cliente', methods=['GET', 'POST'])
def cadastrar_cliente():
    lista_agencias = banco_em_memoria.agencias
    if request.method == 'POST':
        nome_cliente = request.form.get('nome', '')
        cpf_digitado = request.form.get('cpf', '')
        telefone_cliente = request.form.get('telefone', '')
        email_cliente = request.form.get('email') or request.form.get('endereco', '')
        num_agencia = request.form.get('agencia', '')

        if not validar_cpf(cpf_digitado):
            return render_template(
                'cadastrar_cliente.html',
                erro='CPF inválido. Verifique o formato e tente novamente.',
                agencias=lista_agencias
            )
        cpf_cliente = formatar_cpf(cpf_digitado)

        if banco_em_memoria.buscar_cliente(cpf_cliente) is not None:
            return render_template(
                'cadastrar_cliente.html',
                erro='CPF já cadastrado.',
                agencias=lista_agencias
            )

        novo_cliente = Cliente(
            nome=nome_cliente,
            cpf=cpf_cliente,
            telefone=telefone_cliente,
            email=email_cliente
        )
        agencia_escolhida = (
            banco_em_memoria.buscar_agencia(num_agencia)
            or (lista_agencias[0] if lista_agencias else None)
        )
        if agencia_escolhida is not None:
            agencia_escolhida.adicionar_cliente(novo_cliente)
        return redirect(url_for('index'))

    return render_template('cadastrar_cliente.html', agencias=lista_agencias)


# Cria uma conta corrente ou poupança para um cliente já cadastrado.
@app.route('/cadastrar_conta', methods=['GET', 'POST'])
def cadastrar_conta():
    lista_clientes = banco_em_memoria.clientes
    lista_agencias = banco_em_memoria.agencias

    if request.method == 'POST':
        numero_conta = request.form.get('numero', '')
        cpf_digitado = request.form.get('cpf_titular', '')
        tipo_conta = request.form.get('tipo', '')
        num_agencia_form = request.form.get('agencia', '')

        cliente_titular = banco_em_memoria.buscar_cliente(cpf_digitado)
        if cliente_titular is None:
            return render_template(
                'cadastrar_conta.html',
                erro=(
                    'Cliente não cadastrado. Por favor, cadastre o cliente '
                    'antes de criar a conta.'
                ),
                clientes=lista_clientes,
                agencias=lista_agencias
            )

        if banco_em_memoria.buscar_conta(numero_conta) is not None:
            return render_template(
                'cadastrar_conta.html',
                erro='O número desta conta já está em uso.',
                clientes=lista_clientes,
                agencias=lista_agencias
            )

        agencia_conta = (
            banco_em_memoria.buscar_agencia(num_agencia_form)
            or banco_em_memoria.buscar_agencia_do_cliente(cliente_titular.cpf)
            or (lista_agencias[0] if lista_agencias else None)
        )

        if tipo_conta.lower() in ('corrente', 'contacorrente'):
            try:
                limite = float(request.form.get('limite_cheque_especial') or 500.0)
            except ValueError:
                limite = 500.0
            try:
                tarifa = float(request.form.get('tarifa_mensal') or 15.9)
            except ValueError:
                tarifa = 15.9

            nova_conta = ContaCorrente(
                numero=numero_conta,
                saldo=0.0,
                agencia=agencia_conta,
                cpf_titular=cliente_titular.cpf,
                limite_cheque_especial=limite,
                tarifa_mensal=tarifa
            )
        else:
            try:
                taxa = float(request.form.get('taxa_rendimento') or 0.005)
            except ValueError:
                taxa = 0.005

            nova_conta = ContaPoupanca(
                numero=numero_conta,
                saldo=0.0,
                agencia=agencia_conta,
                cpf_titular=cliente_titular.cpf,
                taxa_rendimento=taxa
            )

        cliente_titular.adicionar_conta(nova_conta)
        return redirect(url_for('index'))

    return render_template(
        'cadastrar_conta.html',
        clientes=lista_clientes,
        agencias=lista_agencias
    )


# Executa operações bancárias comuns e específicas de Corrente/Poupança.
@app.route('/operacoes', methods=['GET', 'POST'])
def operacoes():
    mensagem_sucesso = None
    mensagem_erro = None
    extrato_conta = None

    if request.method == 'POST':
        numero_conta_origem = request.form.get('numero_conta', '').strip()
        tipo_operacao = request.form.get('tipo_operacao', '')
        try:
            valor_operacao = float(request.form.get('valor') or 0)
        except (TypeError, ValueError):
            valor_operacao = 0.0

        conta_origem = banco_em_memoria.buscar_conta(numero_conta_origem)
        if not conta_origem:
            mensagem_erro = 'Conta não encontrada no sistema.'
        else:
            if tipo_operacao == 'saldo':
                mensagem_sucesso = (
                    'Consulta realizada. O seu saldo atual é de '
                    f'R$ {conta_origem.get_saldo():.2f}'
                )

            elif tipo_operacao == 'depositar':
                if valor_operacao > 0:
                    conta_origem.depositar(valor_operacao)
                    mensagem_sucesso = (
                        f'Depósito de R$ {valor_operacao:.2f} realizado com sucesso!'
                    )
                else:
                    mensagem_erro = 'Para depositar, o valor deve ser maior que zero.'

            elif tipo_operacao == 'sacar':
                if valor_operacao <= 0:
                    mensagem_erro = 'O valor do saque deve ser maior que zero.'
                elif conta_origem.sacar(valor_operacao):
                    mensagem_sucesso = (
                        f'Saque de R$ {valor_operacao:.2f} realizado com sucesso!'
                    )
                else:
                    mensagem_erro = 'Saldo/limite insuficiente para realizar este saque.'

            elif tipo_operacao == 'transferir':
                numero_conta_destino = request.form.get('conta_destino', '').strip()
                conta_destino = banco_em_memoria.buscar_conta(numero_conta_destino)
                if not conta_destino:
                    mensagem_erro = 'A conta de destino não existe.'
                elif numero_conta_origem == numero_conta_destino:
                    mensagem_erro = (
                        'Não é possível transferir dinheiro para a própria conta.'
                    )
                elif valor_operacao <= 0:
                    mensagem_erro = (
                        'O valor da transferência deve ser maior que zero.'
                    )
                elif conta_origem.sacar(valor_operacao):
                    conta_destino.depositar(valor_operacao)
                    mensagem_sucesso = (
                        f'Transferência de R$ {valor_operacao:.2f} para a conta '
                        f'{numero_conta_destino} concluída!'
                    )
                else:
                    mensagem_erro = (
                        'Saldo/limite insuficiente para realizar esta transferência.'
                    )

            elif tipo_operacao == 'cobrar_tarifa':
                if isinstance(conta_origem, ContaCorrente):
                    conta_origem.cobrar_tarifa_mensal()
                    mensagem_sucesso = (
                        f'Tarifa mensal de R$ {conta_origem.tarifa_mensal:.2f} cobrada! '
                        f'Novo saldo: R$ {conta_origem.get_saldo():.2f}'
                    )
                else:
                    mensagem_erro = 'Cobrança de tarifa é exclusiva para Conta Corrente.'

            elif tipo_operacao == 'extrato':
                if isinstance(conta_origem, ContaCorrente):
                    extrato_conta = conta_origem.emitir_extrato()
                    mensagem_sucesso = (
                        f'Extrato emitido com {len(extrato_conta)} transação(ões).'
                    )
                else:
                    mensagem_erro = 'Emissão de extrato é exclusiva para Conta Corrente.'

            elif tipo_operacao == 'cadastrar_pix':
                if isinstance(conta_origem, ContaCorrente):
                    chave_pix = request.form.get('chave_pix', '')
                    if conta_origem.cadastrar_chave_pix(chave_pix):
                        mensagem_sucesso = (
                            f'Chave Pix "{chave_pix.strip()}" cadastrada com sucesso!'
                        )
                    else:
                        mensagem_erro = 'Chave Pix inválida ou já cadastrada nesta conta.'
                else:
                    mensagem_erro = 'Cadastro de chave Pix é exclusivo para Conta Corrente.'

            elif tipo_operacao == 'aplicar_rendimento':
                if isinstance(conta_origem, ContaPoupanca):
                    ganho = conta_origem.aplicar_rendimento()
                    mensagem_sucesso = (
                        f'Rendimento de R$ {ganho:.2f} aplicado! '
                        f'Novo saldo: R$ {conta_origem.get_saldo():.2f}'
                    )
                else:
                    mensagem_erro = 'Aplicação de rendimento é exclusiva para Conta Poupança.'

            elif tipo_operacao == 'projecao_rendimento':
                if isinstance(conta_origem, ContaPoupanca):
                    try:
                        meses = int(request.form.get('meses') or 1)
                        valor_futuro = conta_origem.consultar_projecao_rendimento(meses)
                        mensagem_sucesso = (
                            f'Projeção para {meses} mês(es) '
                            f'(taxa {conta_origem.taxa_rendimento * 100:.2f}%): '
                            f'R$ {valor_futuro:.2f}'
                        )
                    except ValueError as erro_projecao:
                        mensagem_erro = str(erro_projecao)
                else:
                    mensagem_erro = 'Projeção de rendimento é exclusiva para Conta Poupança.'

            elif tipo_operacao == 'resgate_total':
                if isinstance(conta_origem, ContaPoupanca):
                    valor_resgatado = conta_origem.resgate_total()
                    mensagem_sucesso = (
                        f'Resgate total de R$ {valor_resgatado:.2f} realizado! '
                        f'Saldo atual: R$ {conta_origem.get_saldo():.2f}'
                    )
                else:
                    mensagem_erro = 'Resgate total é exclusivo para Conta Poupança.'
            else:
                mensagem_erro = 'Operação inválida.'

    return render_template(
        'operacoes.html',
        mensagem_sucesso=mensagem_sucesso,
        mensagem_erro=mensagem_erro,
        extrato_conta=extrato_conta
    )


@app.route('/editar_cliente/<cpf>', methods=['GET', 'POST'])
def editar_cliente(cpf):
    cliente = banco_em_memoria.buscar_cliente(cpf)
    if not cliente:
        return redirect(url_for('index'))

    if request.method == 'POST':
        nome = request.form.get('nome', cliente.nome)
        telefone = request.form.get('telefone', cliente.telefone)
        email = request.form.get('email', cliente.email)
        cliente.atualizar_cadastro(nome, telefone, email)
        return redirect(url_for('index'))

    return render_template('editar_cliente.html', cliente=cliente)


@app.route('/excluir_cliente/<cpf>', methods=['POST'])
def excluir_cliente(cpf):
    cliente = banco_em_memoria.buscar_cliente(cpf)
    if cliente:
        if any(conta.saldo > 0 for conta in cliente.get_contas()):
            return redirect(url_for('index', erro=f'Não é possível excluir o cliente {cliente.nome} pois ele tem conta(s) ativa(s) com saldo positivo.'))
        if any(conta.saldo < 0 for conta in cliente.get_contas()):
            return redirect(url_for('index', erro=f'Não é possível excluir o cliente {cliente.nome} pois há saldo devedor.'))
        for conta in list(cliente.get_contas()):
            gravar_conta_apagada(conta)
        agencia = banco_em_memoria.buscar_agencia_do_cliente(cpf)
        if agencia and cliente in agencia.clientes:
            agencia.clientes.remove(cliente)
    return redirect(url_for('index'))


@app.route('/encerrar_conta/<numero>', methods=['POST'])
def encerrar_conta(numero):
    conta_alvo = banco_em_memoria.buscar_conta(numero)
    if conta_alvo:
        if conta_alvo.saldo > 0:
            return redirect(url_for('index', erro=f'Não é possível encerrar a conta {numero} pois ela possui saldo positivo. Realize o saque antes de prosseguir.'))
        if conta_alvo.saldo < 0:
            return redirect(url_for('index', erro=f'Não é possível encerrar a conta {numero} pois ela possui saldo negativo. Regularize o débito antes de prosseguir.'))
        gravar_conta_apagada(conta_alvo)
        for cli in banco_em_memoria.clientes:
            cli.remover_conta(numero)
    return redirect(url_for('index'))

@app.route('/relatorios')
def relatorios():
    relatorio = Relatorio(banco_em_memoria)

    cpf_selecionado = request.args.get('cpf', '').strip()
    cliente_obj = banco_em_memoria.buscar_cliente(cpf_selecionado) if cpf_selecionado else None
    conta_selecionada = request.args.get('numero_conta', '').strip()
    escopo_barras = request.args.get('escopo', 'geral')

    data_inicio_str = request.args.get('data_inicio', '').strip()
    data_fim_str = request.args.get('data_fim', '').strip()
    data_inicio = converter_data_transacao(data_inicio_str) if data_inicio_str else None
    data_fim = converter_data_transacao(data_fim_str) if data_fim_str else None

    dados_pizza = relatorio.distribuicao_patrimonio_cliente(cpf_selecionado)
    contas_barras = (
        cliente_obj.get_contas() 
        if escopo_barras == 'cliente' and cliente_obj 
        else banco_em_memoria.contas
    )

    dados_barras = relatorio.movimentacao_mensal(
        contas = contas_barras,
        data_inicio = data_inicio,
        data_fim = data_fim
    )

    dados_linha = relatorio.evolucao_e_tendencia_conta(
        conta_selecionada,
        data_inicio = data_inicio,
        data_fim = data_fim
    )

    return render_template(
        'relatorios.html',
        cpf_selecionado = cpf_selecionado,
        conta_selecionada = conta_selecionada,
        escopo_barras = escopo_barras,
        data_inicio = data_inicio_str,
        data_fim = data_fim_str,
        dados_pizza = dados_pizza,
        dados_barras = dados_barras,
        dados_linha = dados_linha
    )

if __name__ == '__main__':
    app.run(debug=True)
