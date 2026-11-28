import json
import os
import atexit
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from typing import List, Optional
from flask import Flask, redirect, render_template, request, url_for
app = Flask(__name__)
CAMINHO_ARQUIVO_DADOS = 'data/dados_bancos.json'
# verificador de CPF.
def validar_cpf(cpf):
    cpf_limpo = ''.join(filter(str.isdigit, str(cpf)))
    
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
        cpf_limpo = ''.join(filter(str.isdigit, str(cpf)))
        cliente = next(
            (cliente for cliente in clientes_disponiveis if cliente.cpf == cpf_limpo),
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
        return cls(
            numero=str(dados_agencia.get('numero', '')),
            nome=dados_agencia.get('nome', ''),
            endereco=dados_agencia.get('endereco', '')
        )

    def para_dicionario(self) -> dict:
        # Evita serializar os objetos Cliente inteiros.
        return {
            'numero': self.numero,
            'nome': self.nome,
            'endereco': self.endereco,
            'clientes': [cliente.cpf for cliente in self.clientes]
        }


# Classe que guarda os dados pessoais e as contas de cada cliente.
@dataclass
class Cliente:
    nome: str
    cpf: str
    telefone: str
    endereco: str
    contas: List['Conta'] = field(default_factory=list)

    def atualizar_cadastro(
        self,
        nome: str,
        telefone: str,
        endereco: str
    ) -> None:
        self.nome = nome
        self.telefone = telefone
        self.endereco = endereco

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
    def de_dicionario(cls, dados_cliente: dict) -> 'Cliente':
        return cls(
            nome=dados_cliente.get('nome', ''),
            cpf=''.join(filter(str.isdigit, str(dados_cliente.get('cpf', '')))),
            telefone=dados_cliente.get('telefone', ''),
            endereco=dados_cliente.get('endereco', dados_cliente.get('email', ''))
        )
    def para_dicionario(self) -> dict:
        return {
            'nome': self.nome,
            'cpf': self.cpf,
            'telefone': self.telefone,
            'endereco': self.endereco
        }
# Classe que define as operações comuns a todos os tipos de conta.
@dataclass
class Conta(ABC):
    numero: str
    cpf_titular: str
    num_agencia: str
    senha: str
    saldo: float = 0.0

    @abstractmethod
    def get_tipo(self) -> str:
        pass

    def depositar(self, valor: float) -> None:
        if valor <= 0:
            raise ValueError('O valor do depósito deve ser maior que zero.')
        self.saldo += valor

    def sacar(self, valor: float) -> bool:
        if valor <= 0:
            raise ValueError('O valor do saque deve ser maior que zero.')
        if self.saldo < valor:
            raise ValueError('Saldo insuficiente para realizar o saque.')
        self.saldo -= valor
        return True

    def get_saldo(self) -> float:
        return self.saldo

    @classmethod
    def de_dicionario(cls, dados_conta: dict) -> 'Conta':
        tipo = str(dados_conta.get('tipo', '')).lower()
        classe_conta = ContaCorrente if tipo == 'corrente' else ContaPoupanca
        return classe_conta(
            numero=str(dados_conta.get('numero', '')),
            cpf_titular=''.join(filter(str.isdigit, str(dados_conta.get('cpf_titular', '')))),
            num_agencia=str(dados_conta.get('num_agencia', '001')),
            senha=str(dados_conta.get('senha', '')),
            saldo=float(dados_conta.get('saldo', 0.0))
        )

    def para_dicionario(self) -> dict:
        return {
            'tipo': self.get_tipo(),
            'numero': self.numero,
            'cpf_titular': self.cpf_titular,
            'num_agencia': self.num_agencia,
            'senha': self.senha,
            'saldo': self.saldo
        }
# Tipos específicos de conta.
@dataclass
class ContaCorrente(Conta):
    def get_tipo(self) -> str:
        return 'corrente'
@dataclass
class ContaPoupanca(Conta):
    def get_tipo(self) -> str:
        return 'poupanca'
# Reúne os clientes, as agências e as contas carregados do arquivo JSON.
@dataclass
class DadosBancarios:
    clientes: List[Cliente] = field(default_factory=list)
    agencias: List[Agencia] = field(default_factory=list)
    contas: List[Conta] = field(default_factory=list)

    @classmethod
    def de_dicionario(cls, dados: dict) -> 'DadosBancarios':
        agencias = [
            Agencia.de_dicionario(item)
            for item in dados.get('agencias', [])
        ]
        if not agencias:
            agencias = [Agencia('001', 'Agência Principal', 'Matriz Central')]

        clientes = [
            Cliente.de_dicionario(item)
            for item in dados.get('clientes', [])
        ]
        contas = [
            Conta.de_dicionario(item)
            for item in dados.get('contas', [])
        ]

        # Reconstrói os vínculos entre clientes e agências salvos no JSON.
        clientes_por_cpf = {cliente.cpf: cliente for cliente in clientes}
        dados_agencias = dados.get('agencias', [])
        for indice, agencia in enumerate(agencias):
            cpfs = dados_agencias[indice].get('clientes', []) if indice < len(dados_agencias) else []
            if cpfs and isinstance(cpfs[0], dict):
                cpfs = [item.get('cpf', '') for item in cpfs]
            for cpf in cpfs:
                cliente = clientes_por_cpf.get(''.join(filter(str.isdigit, str(cpf))))
                if cliente is not None:
                    agencia.adicionar_cliente(cliente)

        # Associa cada conta ao cliente.
        for conta in contas:
            cliente = clientes_por_cpf.get(conta.cpf_titular)
            if cliente is not None:
                cliente.adicionar_conta(conta)

        return cls(clientes=clientes, agencias=agencias, contas=contas)
    def para_dicionario(self) -> dict:
        return {
            'clientes': [cliente.para_dicionario() for cliente in self.clientes],
            'agencias': [agencia.para_dicionario() for agencia in self.agencias],
            'contas': [conta.para_dicionario() for conta in self.contas]
        }
@dataclass
class Dashboard:
    num_clientes: int
    num_contas: int
    saldo_total: float
    saldo_medio: float
    maior_conta: Optional[Conta]
    menor_conta: Optional[Conta]
# Lê o arquivo JSON e transforma os registros em objetos Python.
def carregar_dados() -> DadosBancarios:
    if os.path.exists(CAMINHO_ARQUIVO_DADOS):
        with open(CAMINHO_ARQUIVO_DADOS, 'r', encoding='utf-8') as arquivo_dados:
            dados_json = json.load(arquivo_dados)
            return DadosBancarios.de_dicionario(dados_json)

    return DadosBancarios(
        agencias=[Agencia(
            numero="001",
            nome="Agência Principal",
            endereco="Matriz Central"
        )]
    )
# Converte os objetos para dicionários e grava tudo no arquivo JSON.
def salvar_dados(dados_bancarios: DadosBancarios) -> None:
    os.makedirs(os.path.dirname(CAMINHO_ARQUIVO_DADOS), exist_ok=True)
    with open(CAMINHO_ARQUIVO_DADOS, 'w', encoding='utf-8') as arquivo_dados:
        json.dump(
            dados_bancarios.para_dicionario(),
            arquivo_dados,
            indent=4,
            ensure_ascii=False
        )
banco_em_memoria = carregar_dados()
def salvar_ao_encerrar():
    if os.environ.get('WERKZEUG_RUN_MAIN') == 'true':
        print('Salvando dados antes de encerrar o servidor...')
        salvar_dados(banco_em_memoria)
atexit.register(salvar_ao_encerrar)
# Página inicial: calcula os indicadores e aplica o filtro de busca.
@app.route('/')
def index():
    lista_clientes = banco_em_memoria.clientes
    lista_agencias = banco_em_memoria.agencias
    lista_contas = banco_em_memoria.contas
    termo_busca = request.args.get('busca', '').lower().strip()
    if termo_busca:
        lista_clientes = [
            cliente for cliente in lista_clientes
            if termo_busca in cliente.nome.lower()
            or termo_busca in cliente.cpf
        ]
        cpfs_buscados = [cliente.cpf for cliente in lista_clientes]
        contas_filtradas = [
            conta for conta in lista_contas
            if termo_busca in str(conta.numero)
            or termo_busca in conta.cpf_titular
            or conta.cpf_titular in cpfs_buscados
        ]
    else:
        contas_filtradas = lista_contas
    contas_positivas = [
        conta for conta in contas_filtradas
        if conta.saldo > 0
    ]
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
        contas_positivas=contas_positivas,
        dashboard=dashboard,
        termo_busca=termo_busca
    )
# Recebe os dados do formulário e cadastra um novo cliente.
@app.route('/cadastrar_cliente', methods=['GET', 'POST'])
def cadastrar_cliente():
    if request.method == 'POST':
        nome_cliente = request.form.get('nome', '')
        cpf_digitado = request.form.get('cpf', '')
        telefone_cliente = request.form.get('telefone', '')
        endereco_cliente = request.form.get('endereco', '')

        if not validar_cpf(cpf_digitado):
            return render_template(
                'cadastrar_cliente.html',
                erro='CPF inválido. Verifique o formato e tente novamente.'
            )
        cpf_cliente = ''.join(filter(str.isdigit, cpf_digitado))

        if any(
            cliente.cpf == cpf_cliente
            for cliente in banco_em_memoria.clientes
        ):
            return render_template(
                'cadastrar_cliente.html',
                erro='CPF já cadastrado.'
            )
        novo_cliente = Cliente(
            nome=nome_cliente,
            cpf=cpf_cliente,
            telefone=telefone_cliente,
            endereco=endereco_cliente
        )
        banco_em_memoria.clientes.append(novo_cliente)
        if banco_em_memoria.agencias:
            banco_em_memoria.agencias[0].adicionar_cliente(novo_cliente)
        return redirect(url_for('index'))
    return render_template('cadastrar_cliente.html')
# Cria uma conta corrente ou poupança para um cliente já cadastrado.
@app.route('/cadastrar_conta', methods=['GET', 'POST'])
def cadastrar_conta():
    lista_clientes = banco_em_memoria.clientes
    lista_agencias = banco_em_memoria.agencias
    lista_contas = banco_em_memoria.contas

    if request.method == 'POST':
        numero_conta = request.form.get('numero', '')
        cpf_digitado = request.form.get('cpf_titular', '')
        senha_conta = request.form.get('senha', '')
        tipo_conta = request.form.get('tipo', '')
        
        cpf_titular = ''.join(filter(str.isdigit, cpf_digitado)) 
        if not any(
            cliente.cpf == cpf_titular
            for cliente in lista_clientes
        ):
            return render_template(
                'cadastrar_conta.html',
                erro=(
                    'Cliente não cadastrado. Por favor, cadastre o cliente '
                    'antes de criar a conta.'
                ),
                agencias=lista_agencias
            )     
        if any(conta.numero == numero_conta for conta in lista_contas):
            return render_template(
                'cadastrar_conta.html',
                erro='O número desta conta já está em uso.',
                agencias=lista_agencias
            )
        num_agencia_unica = lista_agencias[0].numero if lista_agencias else "001"

        if tipo_conta.lower() == 'corrente':
            nova_conta = ContaCorrente(
                numero=numero_conta,
                cpf_titular=cpf_titular,
                num_agencia=num_agencia_unica,
                senha=senha_conta,
                saldo=0.0
            )
        else:
            nova_conta = ContaPoupanca(
                numero=numero_conta,
                cpf_titular=cpf_titular,
                num_agencia=num_agencia_unica,
                senha=senha_conta,
                saldo=0.0
            )

        banco_em_memoria.contas.append(nova_conta)
        cliente_titular = next(
            (cliente for cliente in lista_clientes if cliente.cpf == cpf_titular),
            None
        )
        if cliente_titular is not None:
            cliente_titular.adicionar_conta(nova_conta)
        return redirect(url_for('index'))
        
    return render_template(
        'cadastrar_conta.html',
        clientes=lista_clientes,
        agencias=lista_agencias
    )
# Executa consulta de saldo, depósito, saque ou transferência.
@app.route('/operacoes', methods=['GET', 'POST'])
def operacoes():
    mensagem_sucesso = None
    mensagem_erro = None
    if request.method == 'POST':
        numero_conta_origem = request.form.get('numero_conta', '')
        senha_informada = request.form.get('senha', '')
        tipo_operacao = request.form.get('tipo_operacao', '')
        try:
            valor_operacao = float(request.form.get('valor', 0))
        except (TypeError, ValueError):
            valor_operacao = 0.0
            
        lista_contas = banco_em_memoria.contas

        conta_origem = next(
            (
                conta for conta in lista_contas
                if conta.numero == numero_conta_origem
            ),
            None
        )
        if not conta_origem:
            mensagem_erro = 'Conta não encontrada no sistema.'
        elif str(conta_origem.senha) != str(senha_informada):
            mensagem_erro = 'Senha incorreta. Operação negada.'
        else:
            if tipo_operacao == 'saldo':
                mensagem_sucesso = (
                    'Consulta realizada. O seu saldo atual é de '
                    f'R$ {conta_origem.saldo:.2f}'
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
                elif conta_origem.saldo >= valor_operacao:
                    conta_origem.sacar(valor_operacao)
                    mensagem_sucesso = (
                        f'Saque de R$ {valor_operacao:.2f} realizado com sucesso!'
                    )
                else:
                    mensagem_erro = 'Saldo insuficiente para realizar este saque.'

            elif tipo_operacao == 'transferir':
                numero_conta_destino = request.form.get('conta_destino', '')
                conta_destino = next(
                    (
                        conta for conta in lista_contas
                        if conta.numero == numero_conta_destino
                    ),
                    None
                )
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
                elif conta_origem.saldo >= valor_operacao:
                    conta_origem.sacar(valor_operacao)
                    conta_destino.depositar(valor_operacao)
                    mensagem_sucesso = (
                        f'Transferência de R$ {valor_operacao:.2f} para a conta '
                        f'{numero_conta_destino} concluída!'
                    )
                else:
                    mensagem_erro = (
                        'Saldo insuficiente para realizar esta transferência.'
                    )

    return render_template(
        'operacoes.html',
        erro=mensagem_erro,
        sucesso=mensagem_sucesso
    )
# Exclui o cliente e remove as contas vinculadas ao seu CPF.
@app.route('/excluir_cliente/<cpf>', methods=['POST'])
def excluir_cliente(cpf):
    banco_em_memoria.clientes = [
        cliente for cliente in banco_em_memoria.clientes
        if cliente.cpf != cpf
    ]
    for agencia in banco_em_memoria.agencias:
        agencia.clientes = [
            cliente for cliente in agencia.clientes
            if cliente.cpf != cpf
        ]

    banco_em_memoria.contas = [
        conta for conta in banco_em_memoria.contas
        if conta.cpf_titular != cpf
    ]

    return redirect(url_for('index'))
# Encerra uma conta pelo número informado na URL.
@app.route('/encerrar_conta/<numero>', methods=['POST'])
def encerrar_conta(numero):
    banco_em_memoria.contas = [
        conta for conta in banco_em_memoria.contas
        if conta.numero != numero
    ]
    return redirect(url_for('index'))
# Permite alterar os dados cadastrais de um cliente existente.
@app.route('/editar_cliente/<cpf>', methods=['GET', 'POST'])
def editar_cliente(cpf):
    lista_clientes = banco_em_memoria.clientes

    cliente_atual = next(
        (cliente for cliente in lista_clientes if cliente.cpf == cpf),
        None
    )
    if not cliente_atual:
        return redirect(url_for('index'))
    if request.method == 'POST':
        novo_nome = request.form.get('nome', '')
        novo_telefone = request.form.get('telefone', '')
        novo_endereco = request.form.get('endereco', '')
        cliente_atual.nome = novo_nome
        cliente_atual.telefone = novo_telefone
        cliente_atual.endereco = novo_endereco
        return redirect(url_for('index'))
    return render_template('editar_cliente.html', cliente=cliente_atual)
if __name__ == '__main__':
    print('Iniciando o servidor Flask...')
    app.run(debug=True)
