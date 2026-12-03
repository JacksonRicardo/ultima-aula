# Publicação na Vercel com Supabase

O Django roda na Vercel e usa PostgreSQL no Supabase. A publicação começa com uma base vazia: não transfira o `db.sqlite3`, os backups ou a chave `.dev-secret` deste computador.

## 1. Banco no Supabase

Crie um projeto dedicado ao evento. Guarde a senha do banco no gerenciador de segredos da hospedagem.

Em **Connect**, copie duas URLs com os valores reais exibidos pelo Supabase:

- **Transaction pooler**, porta **6543**: `DATABASE_URL` da aplicação na Vercel.
- **Direct connection**, ou **Session pooler** na porta **5432** quando a rede só aceitar IPv4: `DIRECT_DATABASE_URL` para as migrações.

Codifique caracteres reservados da senha na URL, como `@` (`%40`), `:` (`%3A`) e `#` (`%23`). A aplicação exige SSL e desativa prepared statements e cursores de servidor para funcionar com o pooler em modo transação.

O aplicativo usa a autenticação do Django. Não precisa de Supabase Auth, chave `anon` ou `service_role` no navegador. No projeto dedicado, abra **Integrations → Data API** e desative **Enable Data API**, pois o acesso aos dados ocorre pelo Django. Desative também **Automatically expose new tables** nas configurações dessa integração. Essas configurações precisam ser conferidas no painel; o código não as altera.

A migração `0005` habilita RLS nas tabelas do Django e remove o acesso dos papéis `anon` e `authenticated`, quando existirem. A migração `0006` remove permissões públicas padrão de novas tabelas e sequências criadas pelo usuário das migrações, tanto globalmente quanto no schema atual. Conecte o Django com o usuário proprietário dessas tabelas, como o usuário `postgres` fornecido pelo Supabase. Use este procedimento no banco dedicado a este aplicativo, pois permissões padrão também afetam novos objetos criados por esse mesmo usuário no banco.

## 2. Preparar a base vazia

Instale as dependências de `requirements.txt`. Em um terminal confiável, defina `DIRECT_DATABASE_URL` e uma `DJANGO_SECRET_KEY` aleatória com pelo menos 50 caracteres no ambiente. Não escreva valores reais em arquivos versionados.

```powershell
.\.venv\Scripts\python.exe tools/prepare_database.py
```

O comando fecha as permissões públicas padrão antes de executar as migrações. Depois, reaplica RLS e remove permissões de `PUBLIC`, `anon` e `authenticated` nas tabelas e sequências do Django, incluindo permissões por coluna. Por fim, verifica o resultado e falha se encontrar exposição. Não importa participantes, altera seus dados nem cria uma senha padrão.

Use esse comando em toda preparação do banco, inclusive após adicionar modelos ou migrações. Ele pode ser repetido para reaplicar as proteções de um banco existente. A migração `0005` sozinha não protege as tabelas de modelos que vierem depois dela. As migrações e as proteções não rodam durante requisições nem automaticamente em builds de preview.

Para criar a conta do organizador, use a mesma conexão no ambiente:

```powershell
$env:DATABASE_URL = $env:DIRECT_DATABASE_URL
$env:DJANGO_DEBUG = '0'
.\.venv\Scripts\python.exe manage.py createsuperuser
```

A senha é solicitada sem aparecer no terminal. A base começa sem pessoas importadas, inscrições ou resultados. A primeira importação é feita pelo painel do organizador.

## 3. Projeto na Vercel

Importe o repositório **JacksonRicardo/ultima-aula**, branch **main**, com a raiz do repositório como diretório do projeto. Use o suporte nativo a **Django**, sem um frontend separado e sem rewrites para `/api`. O arquivo `.python-version` fixa Python 3.12; `config/wsgi.py` é o ponto de entrada.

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

## 5. Verificar e reaplicar as proteções

No terminal confiável, com `DATABASE_URL` apontando para a conexão direta ou o Session pooler do banco do evento e `DJANGO_SECRET_KEY` definida no ambiente, execute:

```powershell
.\.venv\Scripts\python.exe manage.py secure_database --check
```

O modo `--check` consulta somente os catálogos de permissões. Não lê os dados dos participantes nem altera o banco. Ele verifica RLS, permissões de tabela, coluna e sequência, acesso efetivo dos papéis `anon` e `authenticated` e permissões padrão para objetos futuros. Uma falha encerra o comando com código diferente de zero e lista os objetos envolvidos.

Para reaplicar as proteções às tabelas existentes do Django:

```powershell
.\.venv\Scripts\python.exe manage.py secure_database
```

Esse modo executa as alterações e a verificação na mesma transação. Se ainda houver acesso público, inclusive herdado de outro papel, o comando falha e desfaz suas alterações, para que a permissão seja investigada. Tabelas de outros aplicativos não são alteradas. Para aplicar migrações e proteger também modelos novos, prefira sempre `tools/prepare_database.py`.

O comando não faz uma auditoria completa de todo o projeto Supabase: não inspeciona funções, buckets, tabelas de outros aplicativos ou a configuração da Data API. Confira também o **Security Advisor** do projeto correto após mudanças no banco.

Um alerta `RLS enabled no policy` precisa ser avaliado conforme o modelo de acesso. Neste aplicativo, as tabelas são acessadas pelo Django como proprietário e os papéis da API ficam sem acesso. Não crie políticas que liberem todos os registros apenas para remover um aviso. A proteção é específica deste backend; outros projetos que usam a API diretamente precisam de políticas próprias para seus usuários.

Referências: [Django na Vercel](https://vercel.com/docs/frameworks/full-stack/django), [conexões PostgreSQL no Supabase](https://supabase.com/docs/guides/database/connecting-to-postgres), [segurança da Data API](https://supabase.com/docs/guides/api/securing-your-api).
