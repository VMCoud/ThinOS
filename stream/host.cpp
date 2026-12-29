#include "host.h"
#include "video.h"
#include <curl/curl.h>
#include <tinyxml2.h>
#include <openssl/pem.h>
#include <openssl/rand.h>
#include <arpa/inet.h>
#include <unistd.h>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <memory>
#include <cstring>

namespace {
using namespace tinyxml2;
using std::string;
using Bytes = unsigned char*;

template<class T, class F>
auto owned(T* ptr, F release) {
    if (!ptr) throw Failure(70, "Allocation or parse failed");
    return std::unique_ptr<T, F>(ptr, release);
}

void check(bool ok) {
    if (!ok) throw Failure(65, "Invalid pairing response");
}

string randomBytes(int n) {
    string data(n, 0);
    check(RAND_bytes(reinterpret_cast<Bytes>(data.data()), n) == 1);
    return data;
}

string hex(const string& data) {
    const char* digits = "0123456789abcdef";
    string out;
    for (unsigned char c : data) {
        out += digits[c >> 4];
        out += digits[c & 15];
    }
    return out;
}

string unhex(const string& text) {
    check(!text.empty() && text.size() % 2 == 0 && text.size() < 16384);
    auto digit = [](char c) {
        if (c >= '0' && c <= '9') return c - '0';
        if (c >= 'a' && c <= 'f') return c - 'a' + 10;
        if (c >= 'A' && c <= 'F') return c - 'A' + 10;
        throw Failure(65, "Bad hex");
    };
    string out;
    for (size_t i = 0; i < text.size(); i += 2)
        out += char(digit(text[i]) * 16 + digit(text[i+1]));
    return out;
}

string digest(const string& data) {
    string out(32, 0);
    check(EVP_Digest(data.data(), data.size(), reinterpret_cast<Bytes>(out.data()),
                     nullptr, EVP_sha256(), nullptr) == 1);
    return out;
}

// Sunshine's PIN exchange operates on whole blocks without padding.
string cipher(const string& key, string data, bool encrypt) {
    check(key.size() == 16 && data.size() % 16 == 0);
    auto ctx = owned(EVP_CIPHER_CTX_new(), EVP_CIPHER_CTX_free);
    check(EVP_CipherInit_ex(ctx.get(), EVP_aes_128_ecb(), nullptr,
                            reinterpret_cast<const unsigned char*>(key.data()), nullptr, encrypt) == 1);
    check(EVP_CIPHER_CTX_set_padding(ctx.get(), 0) == 1);
    int length = 0;
    auto bytes = reinterpret_cast<Bytes>(data.data());
    check(EVP_CipherUpdate(ctx.get(), bytes, &length, bytes, data.size()) == 1);
    check(size_t(length) == data.size());
    return data;
}

string signature(X509* cert) {
    const ASN1_BIT_STRING* value;
    X509_get0_signature(&value, nullptr, cert);
    check(value && value->length > 0);
    return string(reinterpret_cast<char*>(value->data), value->length);
}

string publicPin(EVP_PKEY* pub) {
    int size = i2d_PUBKEY(pub, nullptr);
    check(size > 0);
    string der(size, 0);
    auto pos = reinterpret_cast<Bytes>(der.data());
    check(i2d_PUBKEY(pub, &pos) == size);
    auto hash = digest(der);
    unsigned char encoded[45];
    EVP_EncodeBlock(encoded, reinterpret_cast<Bytes>(hash.data()), hash.size());
    return "sha256//" + string(reinterpret_cast<char*>(encoded));
}

string pem(X509* cert, EVP_PKEY* key = nullptr) {
    auto mem = owned(BIO_new(BIO_s_mem()), BIO_free);
    check(PEM_write_bio_X509(mem.get(), cert) == 1);
    if (key) check(PEM_write_bio_PrivateKey(mem.get(), key, nullptr, nullptr, 0, nullptr, nullptr) == 1);
    char* data = nullptr;
    long n = BIO_get_mem_data(mem.get(), &data);
    return string(data, n);
}

void save(const string& file, const string& data, bool replace) {
    string temp = file + ".XXXXXX";
    int fd = mkstemp(temp.data());
    if (fd < 0) throw Failure(73, "Cannot create identity");
    bool ok = write(fd, data.data(), data.size()) == ssize_t(data.size()) && fsync(fd) == 0;
    if (close(fd)) ok = false;
    if (ok) {
        if (replace) ok = rename(temp.c_str(), file.c_str()) == 0;
        else ok = link(temp.c_str(), file.c_str()) == 0 || errno == EEXIST;
    }
    unlink(temp.c_str());
    if (!ok) throw Failure(73, "Cannot save identity");
}

void createIdentity(const string& file) {
    auto key = owned(EVP_RSA_gen(2048), EVP_PKEY_free);
    auto cert = owned(X509_new(), X509_free);
    auto name = X509_get_subject_name(cert.get());
    check(X509_set_version(cert.get(), 2) && ASN1_INTEGER_set(X509_get_serialNumber(cert.get()), 1));
    check(X509_NAME_add_entry_by_txt(name, "CN", MBSTRING_ASC,
        reinterpret_cast<const unsigned char*>("ThinOS"), -1, -1, 0) == 1);
    check(X509_set_issuer_name(cert.get(), name) && X509_set_pubkey(cert.get(), key.get()));
    check(X509_gmtime_adj(X509_getm_notBefore(cert.get()), -3600));
    check(X509_gmtime_adj(X509_getm_notAfter(cert.get()), 20L*365*86400));
    check(X509_sign(cert.get(), key.get(), EVP_sha256()) > 0);
    save(file, pem(cert.get(), key.get()), false);
}

struct Reply {
    XMLDocument doc;
    XMLElement* root;
    explicit Reply(const string& xml) {
        if (doc.Parse(xml.data(), xml.size()) != XML_SUCCESS ||
            !(root = doc.FirstChildElement("root")) || root->IntAttribute("status_code") != 200)
            throw Failure(69, "Host rejected request");
    }
    string get(const char* name) const {
        auto node = root->FirstChildElement(name);
        return node && node->GetText() ? node->GetText() : "";
    }
};

size_t append(char* data, size_t size, size_t count, void* dest) {
    auto& result = *static_cast<string*>(dest);
    if (result.size() + size*count > 4*1024*1024) return 0;
    result.append(data, size*count);
    return size*count;
}
}

Host::Host(const string& host) : address(host) {
    const char* config = getenv("XDG_CONFIG_HOME");
    const char* home = getenv("HOME");
    if (!config && !home) throw Failure(73, "Missing home");
    string dir = (config ? string(config) : string(home) + "/.config") + "/thinos/stream/";
    cert = dir + "identity.pem";
    pinFile = dir + hex(digest(address)) + ".pin";
    std::ifstream(pinFile) >> pinnedKey;
}

string Host::request(const string& path, bool tls, bool asset) {
    auto handle = owned(curl_easy_init(), curl_easy_cleanup);
    auto curl = handle.get();
    string url = (tls ? "https://" : "http://") + address + ":" +
                 std::to_string(tls ? port : 47989) + "/" + path +
                 (path.find('?') == string::npos ? "?" : "&") +
                 "uniqueid=0123456789ABCDEF&uuid=" + hex(randomBytes(16));
    string body;
    curl_easy_setopt(curl, CURLOPT_URL, url.c_str());
    curl_easy_setopt(curl, CURLOPT_PROXY, "");
    curl_easy_setopt(curl, CURLOPT_CONNECTTIMEOUT, 3L);
    curl_easy_setopt(curl, CURLOPT_TIMEOUT, path.find("getservercert") != string::npos ? 75L : 12L);
    curl_easy_setopt(curl, CURLOPT_WRITEFUNCTION, append);
    curl_easy_setopt(curl, CURLOPT_WRITEDATA, &body);
    curl_easy_setopt(curl, CURLOPT_FAILONERROR, 1L);
    if (tls) {
        // Sunshine uses a self-signed certificate. Authenticate its paired SPKI.
        if (pinnedKey.size() != 52 || pinnedKey.compare(0, 8, "sha256//") ||
            curl_easy_setopt(curl, CURLOPT_PINNEDPUBLICKEY, pinnedKey.c_str()) != CURLE_OK)
            throw Failure(65, "Pair first");
        curl_easy_setopt(curl, CURLOPT_SSLCERT, cert.c_str());
        curl_easy_setopt(curl, CURLOPT_SSLKEY, cert.c_str());
        curl_easy_setopt(curl, CURLOPT_SSL_VERIFYPEER, 0L);
        curl_easy_setopt(curl, CURLOPT_SSL_VERIFYHOST, 0L);
    }
    auto rc = curl_easy_perform(curl);
    if (rc == CURLE_COULDNT_CONNECT || rc == CURLE_COULDNT_RESOLVE_HOST ||
        rc == CURLE_OPERATION_TIMEDOUT || rc == CURLE_RECV_ERROR)
        throw Failure(75, "Unreachable");
    if (rc != CURLE_OK) throw Failure(65, "Check pairing");
    if (asset && body.compare(0, 8, "\x89PNG\r\n\x1a\n")) throw Failure(69, "Invalid cover");
    return body;
}

bool Host::paired() {
    if (pinnedKey.empty()) {
        Reply info(request("serverinfo", false));
        return false;
    }
    return Reply(request("serverinfo")).get("PairStatus") == "1";
}

void Host::pair() {
    std::filesystem::create_directories(std::filesystem::path(cert).parent_path());
    if (!std::filesystem::exists(cert)) createIdentity(cert);
    auto file = owned(BIO_new_file(cert.c_str(), "r"), BIO_free);
    auto client = owned(PEM_read_bio_X509(file.get(), nullptr, nullptr, nullptr), X509_free);
    auto secretKey = owned(PEM_read_bio_PrivateKey(file.get(), nullptr, nullptr, nullptr), EVP_PKEY_free);
    check(X509_check_private_key(client.get(), secretKey.get()) == 1);
    string pin;
    while (pin.size() < 4) {
        unsigned char value = randomBytes(1)[0];
        if (value < 250) pin += char('0' + value % 10);
    }
    std::cout << "PIN " << pin << std::endl;
    string salt = randomBytes(16);
    string aes = digest(salt + pin).substr(0, 16);
    auto step = [&](const string& query, const char* field, bool tls = false) {
        Reply response(request("pair?devicename=ThinOS&updateState=1&" + query, tls));
        check(response.get("paired") == "1");
        return field ? unhex(response.get(field)) : string();
    };
    string serverPem = step("phrase=getservercert&salt=" + hex(salt) +
                            "&clientcert=" + hex(pem(client.get())), "plaincert");
    auto mem = owned(BIO_new_mem_buf(serverPem.data(), serverPem.size()), BIO_free);
    auto server = owned(PEM_read_bio_X509(mem.get(), nullptr, nullptr, nullptr), X509_free);
    auto pub = owned(X509_get_pubkey(server.get()), EVP_PKEY_free);
    string challenge = randomBytes(16);
    string response = cipher(aes, step("clientchallenge=" + hex(cipher(aes, challenge, true)),
                                       "challengeresponse"), false);
    check(response.size() == 48);
    string secret = randomBytes(16);
    string proof = digest(response.substr(32) + signature(client.get()) + secret);
    string signedSecret = step("serverchallengeresp=" + hex(cipher(aes, proof, true)), "pairingsecret");
    check(signedSecret.size() > 16);
    auto ctx = owned(EVP_MD_CTX_new(), EVP_MD_CTX_free);
    auto data = reinterpret_cast<Bytes>(signedSecret.data());
    check(EVP_DigestVerifyInit(ctx.get(), nullptr, EVP_sha256(), nullptr, pub.get()) == 1);
    check(EVP_DigestVerify(ctx.get(), data + 16, signedSecret.size()-16, data, 16) == 1);
    string expected = digest(challenge + signature(server.get()) + signedSecret.substr(0, 16));
    check(CRYPTO_memcmp(expected.data(), response.data(), 32) == 0);
    check(EVP_MD_CTX_reset(ctx.get()) == 1);
    check(EVP_DigestSignInit(ctx.get(), nullptr, EVP_sha256(), nullptr, secretKey.get()) == 1);
    size_t length = EVP_PKEY_get_size(secretKey.get());
    string sig(length, 0);
    check(EVP_DigestSign(ctx.get(), reinterpret_cast<Bytes>(sig.data()), &length,
                         reinterpret_cast<Bytes>(secret.data()), secret.size()) == 1);
    step("clientpairingsecret=" + hex(secret + sig.substr(0, length)), nullptr);
    pinnedKey = publicPin(pub.get());
    step("phrase=pairchallenge", nullptr, true);
    save(pinFile, pinnedKey, true);
}

std::map<string, int> Host::apps() {
    Reply reply(request("applist"));
    std::map<string, int> result;
    for (auto app = reply.root->FirstChildElement("App"); app; app = app->NextSiblingElement("App")) {
        auto title = app->FirstChildElement("AppTitle");
        auto id = app->FirstChildElement("ID");
        if (!title || !title->GetText() || !id || id->IntText() <= 0) continue;
        string name = title->GetText();
        if (name.size() > 512 || name.find_first_of("\r\n") != string::npos) continue;
        if (!result.emplace(name, id->IntText()).second || result.size() > 1024)
            throw Failure(69, "Ambiguous app list");
    }
    return result;
}

string Host::cover(const string& name) {
    return request("appasset?appid=" + std::to_string(apps().at(name)) + "&AssetType=2&AssetIdx=0", true, true);
}

Launch Host::launch(Options& options, int controllers) {
    using std::to_string;
    Reply info(request("serverinfo"));
    if (info.get("PairStatus") != "1") throw Failure(65, "Pair first");
    auto list = apps();
    if (!list.count(options.app)) throw Failure(66, "App missing");
    int id = list.at(options.app);
    bool busy = info.get("state").find("_SERVER_BUSY") != string::npos;
    if (busy && info.get("currentgame") != to_string(id)) throw Failure(67, "Host busy");
    auto& config = options.config;
    int modes = info.get("ServerCodecModeSupport").empty() ? SCM_H264 :
                std::stoi(info.get("ServerCodecModeSupport"));
    config.supportedVideoFormats = compatibleFormats(options, modes);
    if (!config.supportedVideoFormats) throw Failure(68, "Incompatible codec");
    string key = randomBytes(16);
    memcpy(config.remoteInputAesKey, key.data(), key.size());
    uint32_t keyId;
    memcpy(&keyId, randomBytes(4).data(), 4);
    memcpy(config.remoteInputAesIv, &keyId, 4);
    string query = busy ? "resume?" : "launch?";
    query += "appid=" + to_string(id) + "&mode=" + to_string(config.width) + "x" +
             to_string(config.height) + "x" + to_string(config.fps) +
             "&additionalStates=1&sops=0&rikey=" + hex(key) +
             "&rikeyid=" + to_string(int32_t(ntohl(keyId))) +
             "&localAudioPlayMode=0&surroundAudioInfo=" +
             to_string(SURROUNDAUDIOINFO_FROM_AUDIO_CONFIGURATION(config.audioConfiguration)) +
             "&remoteControllersBitmap=" + to_string(controllers) + "&gcmap=" +
             to_string(controllers) + "&gcpersist=0" + LiGetLaunchUrlQueryParameters();
    Reply response(request(query));
    return {info.get("appversion"), info.get("GfeVersion"), response.get("sessionUrl0"), modes};
}
