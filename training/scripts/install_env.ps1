# install_env.ps1 - staged install of the Jarvis training stack (native Windows / Blackwell).
# Logs everything to training/logs/pip_install.log. Torch cu128 goes FIRST so no CPU wheel
# sneaks in. Each stage records its exit code; a final sentinel marks completion.
$ErrorActionPreference = 'Continue'
$root = 'C:\Users\NEILG\Desktop\Jarvis\training'
$py   = "$root\.venv\Scripts\python.exe"
$log  = "$root\logs\pip_install.log"
if (Test-Path $log) { Remove-Item $log -Force }

function Stage($name, [scriptblock]$block) {
  "==================== STAGE: $name ====================" | Tee-Object -FilePath $log -Append
  & $block *>> $log
  $rc = $LASTEXITCODE
  "---- STAGE $name exit=$rc ----" | Tee-Object -FilePath $log -Append
  return $rc
}

Stage 'pip-upgrade' { & $py -m pip install --upgrade pip setuptools wheel }
Stage 'torch-cu128' { & $py -m pip install "torch" --index-url https://download.pytorch.org/whl/cu128 }
Stage 'triton-windows' { & $py -m pip install "triton-windows" }
Stage 'unsloth' { & $py -m pip install "unsloth" "unsloth_zoo" }
Stage 'trl-stack' { & $py -m pip install "transformers" "datasets" "trl" "bitsandbytes" "accelerate" "peft" }
Stage 'aux' { & $py -m pip install "pyyaml" "requests" "huggingface_hub" "gguf" "sentencepiece" "protobuf" "numpy" }

"INSTALL_DONE" | Tee-Object -FilePath $log -Append
& $py -m pip freeze *>> $log
