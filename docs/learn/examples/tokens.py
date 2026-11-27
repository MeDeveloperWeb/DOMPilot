"""How our tokenizer cuts a pair into tokens (section 1-2 of 01-how-dompilot-decides.md)."""
from transformers import AutoTokenizer

tok = AutoTokenizer.from_pretrained("cross-encoder/ms-marco-MiniLM-L6-v2")
pair = tok("click the Sign in button", 'button "Sign in"')
print("token ids:", pair["input_ids"])
print("tokens   :", tok.convert_ids_to_tokens(pair["input_ids"]))
print("segment  :", pair["token_type_ids"], "(0 = instruction, 1 = element)")
