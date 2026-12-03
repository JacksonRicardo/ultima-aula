# Publicação na Vercel com Supabase

O Django roda na Vercel e usa PostgreSQL no Supabase. A publicação começa com uma base vazia: não transfira o `db.sqlite3`, os backups ou a chave `.dev-secret` deste computador.

## 1. Banco no Supabase

Crie um projeto dedicado ao evento. Guarde a senha do banco no gerenciador de segredos da hospedagem.

Em **Connect**, copie duas URLs com os valores reais exibidos pelo Supabase:

- **Transaction pooler**, porta **6543**: `DATABASE_URL` da aplicação na Vercel.
- **Direct connection**, ou **Session pooler** na porta **5432** quando a rede só aceitar IPv4: `DIRECT_DATABASE_URL` para as migrações.

Codifique caracteres reservados da senha na URL, como `@` (`%40`), `:` (`%3A`) e `#` (`%23`). A aplicação exige SSL e desativa prepared statements e cursores de servidor para funcionar com o pooler em modo transação.

O aplicativo usa a autenticação do Django. Não precisa de Supabase Auth, chave `anon` ou `service_role` no navegador. Desative a **Data API** no projeto dedicado, pois o acesso aos dados ocorre pelo Django. A migração `0005` também habilita RLS nas tabelas do Django e remove o acesso dos papéis `anon` e `authenticated`, quando existirem. Conecte o Django com o usuário proprietário dessas tabelas, como o usuário `postgres` fornecido pelo Supabase.

## 2. Preparar a base vazia

Instale as dependências de `requirements.txt`. Em um terminal confiável, defina `DIRECT_DATABASE_URL` e uma `DJANGO_SECRET_KEY` aleatória com pelo menos 50 caracteres no ambiente. Não escreva valores reais em arquivos versionados.

```powershell
.\.venv\Scripts\python.exe tools/prepare_database.py
```

O comando aplica as migrações e cria somente a estrutura e os registros internos necessários ao Django. Não importa participantes nem cria uma senha padrão. Execute novamente após novas migrações, antes de publicar uma versão que dependa delas. As migrações não rodam durante requisições nem automaticamente em builds de preview.

Para criar a conta do organizador, use a mesma conexão no ambiente:

```powershell
$env:DATABASE_URL = $env:DIRECT_DATABASE_URL
$env:DJANGO_DEBUG = '0'
.\.venv\Scripts\python.exe manage.py createsuperuser
```

A senha é solicitada sem aparecer no terminal. A base começa sem pessoas importadas, inscrições ou resultados. A primeira importação é feita pelo painel do organizador.

## 3. Projeto na Vercel

Importe o repositório **EduTech-Labs/ultima-aula**, branch **main**, com a raiz do repositório como diretório do projeto. Use o suporte nativo a **Django**, sem um frontend separado e sem rewrites para `/api`. O arquivo `.python-version` fixa Python 3.12; `config/wsgi.py` é o ponto de entrada.

Configure estas variáveis para **Production**:

| Variável | Valor |
| --- | --- |
| `DATABASE_URL` | URL do Transaction pooler do Supabase |
| `DJANGO_SECRET_KEY` | Chave aleatória exclusiva e persistente |
| `DJANGO_DEBUG` | `0` |
| `DJANGO_ALLOWED_HOSTS` | Domínio próprio, se houver |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | Origem HTTPS do domínio próprio, se houver |

Os domínios exatos de produção, branch e deployment informados pela Vercel são incluídos automaticamente nas configurações de hosts e CSRF. Na Vercel, o modo de depuração fica desativado e o cabeçalho HTTPS do proxy é reconhecido.

Não configure um build que execute migrações contra produção. A Vercel instala as dependências e executa `collectstatic` automaticamente, servindo CSS, JavaScript e imagens pela CDN. `vercel.json` define até 60 segundos por requisição.

Se habilitar **Preview**, use outro banco/projeto Supabase e outra chave, para manter os dados de produção separados. Não copie a conexão de produção para previews. Nunca configure `DJANGO_SECRET_KEY` ou URLs de banco como variáveis públicas.

## 4. Conferir a publicação

Após preparar o banco e publicar, verifique:

1. A página pública abre por HTTPS, com estilos, logos, scripts e contador de 45 vagas.
2. O login do organizador funciona e o painel começa vazio.
3. A importação, a inscrição por CPF, a exportação e os dois sorteios funcionam.
4. Atualizar a página preserva as inscrições e os resultados no Supabase.
5. O acesso aos dados exige o organizador; as tabelas não ficam acessíveis pela Data API.

Os arquivos `.env*`, `.vercel/`, bancos locais e evidências não entram no envio feito pela CLI. O README permanece dedicado às funcionalidades e capturas de tela.

Referências: [Django na Vercel](https://vercel.com/docs/frameworks/full-stack/django), [conexões PostgreSQL no Supabase](https://supabase.com/docs/guides/database/connecting-to-postgres), [segurança da Data API](https://supabase.com/docs/guides/api/securing-your-api).
