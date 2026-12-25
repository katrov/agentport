-- AgentPort: базовая настройка Neovim.
--
-- Git (fugitive + gitsigns), LSP, форматирование (conform.nvim),
-- линтеры (nvim-lint) и автодополнение (nvim-cmp).
-- Плагины качает lazy.nvim при первом запуске (нужна сеть); без сети
-- Neovim стартует как обычный редактор без плагинов.
--
-- Чтобы переопределить: создай свой ~/.config/nvim/init.lua — он имеет
-- приоритет над этим файлом (агентпорт не перезаписывает пользовательские
-- конфиги).

vim.g.mapleader = " "
vim.g.maplocalleader = " "

-- ---------------------------------------------------------------------------
-- Базовые опции
-- ---------------------------------------------------------------------------
local opt = vim.opt
opt.number = true
opt.relativenumber = true
opt.signcolumn = "yes"
opt.cursorline = true
opt.expandtab = true
opt.shiftwidth = 2
opt.tabstop = 2
opt.softtabstop = 2
opt.smartindent = true
opt.wrap = false
opt.scrolloff = 8
opt.sidescrolloff = 8
opt.ignorecase = true
opt.smartcase = true
opt.undofile = true
opt.termguicolors = true
opt.mouse = "a"
opt.clipboard = "unnamedplus"
opt.splitright = true
opt.splitbelow = true
opt.completeopt = "menu,menuone,noselect"
opt.hlsearch = false
opt.incsearch = true
opt.showmode = false

-- ---------------------------------------------------------------------------
-- lazy.nvim: менеджер плагинов (bootstrap при первом запуске)
-- ---------------------------------------------------------------------------
local lazypath = vim.fn.stdpath("data") .. "/lazy/lazy.nvim"
if not (vim.uv or vim.loop).fs_stat(lazypath) then
  local ok, _ = pcall(vim.fn.system, {
    "git", "clone", "--filter=blob:none", "--branch=stable",
    "https://github.com/folke/lazy.nvim.git", lazypath,
  })
  if not ok then
    vim.notify(
      "Не удалось скачать lazy.nvim (нет сети?) — работаем без плагинов.",
      vim.log.levels.WARN
    )
  end
end
vim.opt.rtp:prepend(lazypath)

-- ---------------------------------------------------------------------------
-- LSP: хоткеи навигации (работают для любого языка)
-- ---------------------------------------------------------------------------
vim.api.nvim_create_autocmd("LspAttach", {
  group = vim.api.nvim_create_augroup("agentport-lsp", { clear = true }),
  callback = function(ev)
    local map = function(keys, func, desc)
      vim.keymap.set("n", keys, func, { buffer = ev.buf, desc = "LSP: " .. desc })
    end
    map("gd", vim.lsp.buf.definition, "перейти к определению")
    map("gr", vim.lsp.buf.references, "ссылки")
    map("K", vim.lsp.buf.hover, "подсказка")
    map("<leader>rn", vim.lsp.buf.rename, "переименовать")
    map("<leader>ca", vim.lsp.buf.code_action, "code action")
    map("[d", vim.diagnostic.goto_prev, "предыдущая диагностика")
    map("]d", vim.diagnostic.goto_next, "следующая диагностика")
  end,
})

-- Git-хоткеи (fugitive)
vim.keymap.set("n", "<leader>gs", "<cmd>Git<CR>", { desc = "git status (fugitive)" })
vim.keymap.set("n", "<leader>gb", "<cmd>Gblame<CR>", { desc = "git blame" })

-- ---------------------------------------------------------------------------
-- LSP-серверы: ставятся в образ (npm/pip) и берутся из PATH.
-- Имена — конфиги nvim-lspconfig (pyright, ts_ls, bashls, yamlls, jsonls, dockerls).
-- ---------------------------------------------------------------------------
local lsp_servers = {
  "bashls",
  "pyright",
  "ts_ls",
  "yamlls",
  "jsonls",
  "dockerls",
}

-- ---------------------------------------------------------------------------
-- Плагины
-- ---------------------------------------------------------------------------
local ok, lazy = pcall(require, "lazy")
if ok then
  lazy.setup({
    -- ---- git ---------------------------------------------------------------
    { "tpope/vim-fugitive", cmd = { "Git", "G", "Gdiff", "Gblame", "Gstatus" } },
    { "lewis6991/gitsigns.nvim", opts = {} },

    -- ---- LSP-клиент --------------------------------------------------------
    {
      "neovim/nvim-lspconfig",
      config = function()
        -- nvim-lspconfig 2.x: серверы включаются через vim.lsp.enable();
        -- старый require("lspconfig").<server>.setup() удалён.
        for _, name in ipairs(lsp_servers) do
          vim.lsp.enable(name)
        end
      end,
    },

    -- ---- форматирование (стили) -------------------------------------------
    {
      "stevearc/conform.nvim",
      event = { "BufWritePre" },
      opts = {
        formatters_by_ft = {
          python = { "ruff_format" },
          javascript = { "prettier" },
          javascriptreact = { "prettier" },
          typescript = { "prettier" },
          typescriptreact = { "prettier" },
          json = { "prettier" },
          yaml = { "prettier" },
          markdown = { "prettier" },
          css = { "prettier" },
          html = { "prettier" },
        },
        format_on_save = {
          timeout_ms = 500,
          lsp_format = "fallback",
        },
      },
    },

    -- ---- линтеры -----------------------------------------------------------
    {
      "mfussenegger/nvim-lint",
      event = { "BufReadPost", "BufWritePost" },
      config = function()
        local lint = require("lint")
        lint.linters_by_ft = {
          python = { "ruff" },
          sh = { "shellcheck" },
          bash = { "shellcheck" },
          zsh = { "shellcheck" },
          yaml = { "yamllint" },
        }
        vim.api.nvim_create_autocmd({ "BufWritePost", "BufReadPost" }, {
          group = vim.api.nvim_create_augroup("agentport-lint", { clear = true }),
          callback = function()
            lint.try_lint()
          end,
        })
      end,
    },

    -- ---- автодополнение ----------------------------------------------------
    {
      "hrsh7th/nvim-cmp",
      event = "InsertEnter",
      dependencies = {
        "hrsh7th/cmp-nvim-lsp",
        "hrsh7th/cmp-buffer",
        "hrsh7th/cmp-path",
      },
      config = function()
        local cmp = require("cmp")
        cmp.setup({
          sources = cmp.config.sources({
            { name = "nvim_lsp" },
            { name = "buffer" },
            { name = "path" },
          }),
          mapping = cmp.mapping.preset.insert({
            ["<C-b>"] = cmp.mapping.scroll_docs(-4),
            ["<C-f>"] = cmp.mapping.scroll_docs(4),
            ["<C-Space>"] = cmp.mapping.complete(),
            ["<CR>"] = cmp.mapping.confirm({ select = true }),
          }),
        })
      end,
    },
  })
end
