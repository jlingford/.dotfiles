return {
  "anomalyco/blood",
  lazy = false,
  config = function(plugin)
    vim.opt.rtp:append(plugin.dir .. "/editors/nvim")
    vim.cmd("runtime! ftdetect/blood.lua")
  end,
}
