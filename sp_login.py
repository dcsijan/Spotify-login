import hashlib
import struct
import time
import requests
import logging
import sp_client_token_pb2 as pb
import spotify_login_v5_pb2 as SpotifyLoginV5

# -------------------- Color Setup --------------------
try:
    from colorama import init, Fore, Style
    init(autoreset=True)  # Automatically reset colors after each print
except ImportError:
    # Fallback if colorama is not installed
    class Fore:
        RED = GREEN = YELLOW = CYAN = MAGENTA = BLUE = ''
    class Style:
        RESET_ALL = ''
        BRIGHT = ''

def color_print(color, text, bright=False):
    """Helper to print colored text."""
    prefix = Style.BRIGHT if bright else ''
    print(f"{prefix}{color}{text}{Style.RESET_ALL}")

# -------------------- Hashcash Solvers --------------------
def trailing_zero_bits(h):
    length = 0
    for b in reversed(h):
        if b == 0:
            length += 8
        else:
            tz = (b & -b).bit_length() - 1
            length += tz
            break
    return length

def solve_hashcash_generic(prefix_bytes: bytes, difficulty: int) -> bytes:
    l1 = 0
    l2 = 0
    start = time.time()
    while True:
        suffix = struct.pack(">Q", l1) + struct.pack(">Q", l2)
        digest = hashlib.sha1(prefix_bytes + suffix).digest()
        if trailing_zero_bits(digest) >= difficulty:
            elapsed = time.time() - start
            color_print(Fore.CYAN, f"Generic hashcash solved in {elapsed:.2f} seconds", bright=True)
            return suffix
        l1 += 1
        l2 += 1

def solve_hashcash_login(login_context: bytes, prefix: bytes, difficulty: int) -> bytes:
    login_context_sum = hashlib.sha1(login_context).digest()
    l1 = struct.unpack(">Q", login_context_sum[12:20])[0]
    l2 = 0
    start = time.time()
    while True:
        suffix = struct.pack(">Q", l1) + struct.pack(">Q", l2)
        digest = hashlib.sha1(prefix + suffix).digest()
        if trailing_zero_bits(digest) >= difficulty:
            elapsed = time.time() - start
            color_print(Fore.CYAN, f"Login hashcash solved in {elapsed:.2f} seconds", bright=True)
            return suffix
        l1 += 1
        l2 += 1

# -------------------- Headers and Requests --------------------
class SpotifyHeaders:
    def getModel(self): return "GM1917"
    def getManufacturer(self): return "Xiaomi"
    def getBrand(self): return "Redmi"
    def getClientTokenId(self): return "9a8d2f0ce77a4e248bb71fefcb557637"
    def getDeviceId(self): return "2e6f6aacaf8ddddd"
    def getAppVersion(self): return "8.7.82.94"

headers_config = SpotifyHeaders()
REQ_HEADERS = {
    "Accept": "application/x-protobuf",
    "Content-Type": "application/x-protobuf",
    "User-Agent": f"Spotify/{headers_config.getAppVersion()} Android/33 ({headers_config.getModel()})"
}

# -------------------- STEP 1: Get Challenge --------------------
color_print(Fore.YELLOW, "\n--- Step 1: Requesting Challenge ---", bright=True)
req1 = pb.SPClient()
req1.int_value = 1
req1.deviceInfo.device_id = headers_config.getClientTokenId()
req1.deviceInfo.app_version = headers_config.getAppVersion()
req1.deviceInfo.field3.app_version2 = headers_config.getDeviceId()

inner = req1.deviceInfo.field3.field3.inner
inner.os_sdk = headers_config.getModel()
inner.os_sdk_repeat = headers_config.getModel()
inner.os_type = headers_config.getBrand()
inner.unknown_text = headers_config.getManufacturer()
inner.unknown_int_val = 33
inner.unknown_int_val2 = 32
inner.unknown_str_val = "13"
inner.inner_number.first_num = 1080
inner.inner_number.first_num2 = 2177
inner.inner_number.first_num3 = 392
inner.inner_number.first_num4 = 440
inner.inner_number.first_num5 = 440

response1 = requests.post('https://clienttoken.spotify.com/v1/clienttoken', 
                         headers=REQ_HEADERS, 
                         data=req1.SerializeToString())

sp_resp1 = pb.SPClientTokenResponse()
sp_resp1.ParseFromString(response1.content)

challenge_token = sp_resp1.client_token.client_token
hashcash_prefix = sp_resp1.client_token.client_token_sub.sub_inner.unknown_token
difficulty = sp_resp1.client_token.client_token_sub.sub_inner.unknown_int_value

color_print(Fore.GREEN, f"Received Token: {challenge_token[:20]}...")
color_print(Fore.CYAN, f"Hashcash Challenge: {hashcash_prefix} (Diff: {difficulty})")

# -------------------- STEP 2: Solve Hashcash --------------------
color_print(Fore.YELLOW, "\n--- Step 2: Solving Hashcash ---", bright=True)
solution_hex = solve_hashcash_generic(bytes.fromhex(hashcash_prefix), difficulty)
color_print(Fore.GREEN, f"Solution: {solution_hex.hex().upper()}")

# -------------------- STEP 3: Final Token Request --------------------
color_print(Fore.YELLOW, "\n--- Step 3: Requesting Final Token ---", bright=True)
req2 = pb.SPClientWithToken()
req2.unknown_int_val = 2
req2.token_info.client_token = challenge_token

# Some Spotify endpoints expect UPPERCASE HEX:
solution_hex_string = solution_hex.hex().upper()
req2.token_info.token_inner.unknown_int_val = 3
req2.token_info.token_inner.token_sub.unknown_token = solution_hex_string

response2 = requests.post('https://clienttoken.spotify.com/v1/clienttoken', 
                         headers=REQ_HEADERS, 
                         data=req2.SerializeToString())

if response2.status_code == 200:
    sp_resp2 = pb.SPClientWithTokenResponse()
    sp_resp2.ParseFromString(response2.content)
    final_token = sp_resp2.client_token.client_token
    color_print(Fore.GREEN, "\n--- SUCCESS: Final Client Token ---", bright=True)
    color_print(Fore.GREEN, final_token)
else:
    color_print(Fore.RED, f"Failed at Step 3: {response2.status_code}", bright=True)
    color_print(Fore.RED, response2.content)
    exit(1)

# -------------------- Login Part --------------------
# Setup logging (still used, but prints will be colored)
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class Header:
    def __init__(self, client_id, client_key):
        self.client_id = client_id
        self.client_key = client_key

class Session:
    def __init__(self, email, password):
        self.email = email
        self.password = password
    def get_email_address(self): return self.email
    def get_password(self): return self.password

class SpotifyLoginProto:
    def __init__(self, session, header):
        self.session = session
        self.header = header

    def create_payload(self) -> bytes:
        try:
            challenge_type = SpotifyLoginV5.ChallengeType()
            challenge_type.challengeId.extend([1, 2])

            device_cred = SpotifyLoginV5.DeviceCred()
            device_cred.clientId = self.header.client_id
            device_cred.deviceId = self.header.client_key

            user_info = SpotifyLoginV5.UserInformation()
            user_info.email = self.session.get_email_address()
            user_info.password = self.session.get_password()
            user_info.challengeType.CopyFrom(challenge_type)

            login_message = SpotifyLoginV5.LoginMessage()
            login_message.deviceCred.CopyFrom(device_cred)
            login_message.userInformation.CopyFrom(user_info)

            return login_message.SerializeToString()
        except Exception as e:
            logger.error(f"Error creating login protobuf: {e}")
            raise

# --- Login Execution ---
color_print(Fore.YELLOW, "\n--- Login Step 1: Initial Login Request ---", bright=True)

req_session = Session("salman0909@gmail.com", "L@molamo02")
req_header = Header(
    client_id="9a8d2f0ce77a4e248bb71fefcb557637",
    client_key="2e6f6aacaf8ddddd"
)

login_proto = SpotifyLoginProto(req_session, req_header)
login_payload = login_proto.create_payload()

login_url = "https://login5.spotify.com/v3/login"
login_headers = {
    "Accept": "application/x-protobuf",
    "client-token": final_token,
    "Content-Type": "application/x-protobuf",
    "User-Agent": "Spotify/8.7.82.94 Android/33 (GM1917)",
}

response = requests.post(login_url, headers=login_headers, data=login_payload)

if response.status_code != 200:
    color_print(Fore.RED, f"Initial login failed: {response.status_code}", bright=True)
    color_print(Fore.RED, response.content)
    exit(1)

login_resp = SpotifyLoginV5.LoginResponse()
login_resp.ParseFromString(response.content)

login_token_bytes = login_resp.loginToken
challenge_creds = login_resp.creds.challengeObject.challengeCredentials
challenge_token_bytes = challenge_creds.challengeToken
difficulty = challenge_creds.challengeType  # Usually 1

color_print(Fore.GREEN, f"Login Token Received: {login_token_bytes.hex()[:20]}...")
color_print(Fore.GREEN, f"Challenge Token Received: {challenge_token_bytes.hex()[:20]}...")
color_print(Fore.CYAN, f"Difficulty: {difficulty}")

# --- Solve Hashcash for Login ---
color_print(Fore.YELLOW, "\n--- Login Step 2: Solving Hashcash ---", bright=True)

start_time_ns = time.perf_counter_ns()

solution_bytes = solve_hashcash_login(login_token_bytes, challenge_token_bytes, difficulty)

end_time_ns = time.perf_counter_ns()
solve_duration_ns = end_time_ns - start_time_ns

print(f"Hashcash solved in: {solve_duration_ns} nanoseconds")

# --- Build Final Login Request ---
challenge_type_list = SpotifyLoginV5.ChallengeType()
challenge_type_list.challengeId.extend([1, 2])

session_num = SpotifyLoginV5.SessionNumber()
session_num.sessionData = solve_duration_ns

challenge_solve = SpotifyLoginV5.ChallengeSolve()
challenge_solve.hashcashToken = solution_bytes  # raw bytes
challenge_solve.sessionNumber.CopyFrom(session_num)

full_challenge_obj = SpotifyLoginV5.FullChallengeObject()
full_challenge_obj.challengeSolve.CopyFrom(challenge_solve)

challenge_message = SpotifyLoginV5.ChallengeMessage()
challenge_message.challengeObject.CopyFrom(full_challenge_obj)

user_info = SpotifyLoginV5.UserInformation()
user_info.email = "salman0909@gmail.com"
user_info.password = "L@molamo02"
user_info.challengeType.CopyFrom(challenge_type_list)

device_cred = SpotifyLoginV5.DeviceCred()
device_cred.clientId = "9a8d2f0ce77a4e248bb71fefcb557637"
device_cred.deviceId = "2e6f6aacaf8ddddd"

full_login = SpotifyLoginV5.FullLogin()
full_login.deviceCred.CopyFrom(device_cred)
full_login.storedToken = login_token_bytes
full_login.loginTokenMessage.CopyFrom(challenge_message)
full_login.userInformation.CopyFrom(user_info)

final_payload = full_login.SerializeToString()

final_headers = login_headers.copy()
if "Content-Length" in final_headers:
    del final_headers["Content-Length"]

color_print(Fore.YELLOW, "\n--- Login Step 3: Sending Final Challenge Response ---", bright=True)
response = requests.post(login_url, headers=final_headers, data=final_payload)
print(response.headers)
color_print(Fore.CYAN, f"Status Code: {response.status_code}")

if response.status_code == 200:
    final_res = SpotifyLoginV5.LoginSessionResponse()
    final_res.ParseFromString(response.content)
    color_print(Fore.GREEN, "\n=== Login Success ===", bright=True)

    # Extract session credentials if present
    if final_res.HasField('sessionCredentials'):
        creds = final_res.sessionCredentials
        color_print(Fore.CYAN, f"Username: {creds.username}")
        # Truncate long tokens for display
        auth_token = creds.authenticationToken
        if len(auth_token) > 50:
            auth_token = auth_token[:50] + "..."
        color_print(Fore.CYAN, f"Auth Token: {auth_token}")
        stored_token = creds.storedToken
        if len(stored_token) > 50:
            stored_token = stored_token[:50] + "..."
        color_print(Fore.CYAN, f"Stored Token: {stored_token}")
        color_print(Fore.CYAN, f"Session Expires In: {creds.sessionExpireTime} seconds")
    else:
        # Fallback: print the whole object
        color_print(Fore.YELLOW, "No sessionCredentials field, full response:")
        color_print(Fore.YELLOW, final_res)
else:
    color_print(Fore.RED, "Raw Error Content (hex):", bright=True)
    color_print(Fore.RED, response.content.hex())