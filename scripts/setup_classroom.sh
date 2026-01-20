#!/bin/bash
# Setup script for classroom deployment

set -e

echo "🎓 OICS Classroom Setup"
echo "======================"

# Check dependencies
command -v docker >/dev/null 2>&1 || { echo "Docker is required but not installed. Aborting." >&2; exit 1; }
command -v docker-compose >/dev/null 2>&1 || { echo "Docker Compose is required but not installed. Aborting." >&2; exit 1; }
command -v hostapd >/dev/null 2>&1 || { echo "hostapd is required for Wi-Fi hotspot. Installing..."; sudo apt-get install -y hostapd; }
command -v dnsmasq >/dev/null 2>&1 || { echo "dnsmasq is required for DHCP. Installing..."; sudo apt-get install -y dnsmasq; }

# Get network interface
INTERFACE=$(ip route | grep default | awk '{print $5}' | head -n1)
echo "🌐 Using network interface: $INTERFACE"

# Configure static IP
read -p "Enter static IP for server [192.168.1.100]: " STATIC_IP
STATIC_IP=${STATIC_IP:-192.168.1.100}

read -p "Enter network subnet [192.168.1.0/24]: " SUBNET
SUBNET=${SUBNET:-192.168.1.0/24}

# Configure Wi-Fi hotspot
read -p "Enter Wi-Fi SSID [OICS-Classroom]: " WIFI_SSID
WIFI_SSID=${WIFI_SSID:-OICS-Classroom}

read -p "Enter Wi-Fi Password [oics12345]: " WIFI_PASS
WIFI_PASS=${WIFI_PASS:-oics12345}

echo ""
echo "📝 Configuration Summary:"
echo "   Server IP:    $STATIC_IP"
echo "   Subnet:       $SUBNET"
echo "   Wi-Fi SSID:   $WIFI_SSID"
echo "   Wi-Fi Pass:   $WIFI_PASS"
echo ""

read -p "Proceed with setup? (y/n): " -n 1 -r
echo
if [[ ! $REPLY =~ ^[Yy]$ ]]; then
    echo "Setup cancelled."
    exit 1
fi

# Set static IP
echo "🔧 Configuring static IP..."
sudo tee /etc/netplan/99-oics.yaml > /dev/null <<EOF
network:
  version: 2
  renderer: networkd
  ethernets:
    $INTERFACE:
      addresses:
        - $STATIC_IP/24
      nameservers:
        addresses: [8.8.8.8, 8.8.4.4]
EOF

sudo netplan apply

# Configure hostapd (Wi-Fi hotspot)
echo "📡 Configuring Wi-Fi hotspot..."
sudo tee /etc/hostapd/hostapd.conf > /dev/null <<EOF
interface=wlan0
driver=nl80211
ssid=$WIFI_SSID
hw_mode=g
channel=7
wmm_enabled=0
macaddr_acl=0
auth_algs=1
ignore_broadcast_ssid=0
wpa=2
wpa_passphrase=$WIFI_PASS
wpa_key_mgmt=WPA-PSK
wpa_pairwise=TKIP
rsn_pairwise=CCMP
EOF

# Configure dnsmasq (DHCP server)
echo "🌐 Configuring DHCP server..."
sudo tee /etc/dnsmasq.conf > /dev/null <<EOF
interface=wlan0
dhcp-range=192.168.1.101,192.168.1.200,12h
dhcp-option=3,192.168.1.100
dhcp-option=6,192.168.1.100
server=8.8.8.8
server=8.8.4.4
log-queries
log-dhcp
EOF

# Enable IP forwarding
echo "🔄 Enabling IP forwarding..."
sudo sed -i 's/#net.ipv4.ip_forward=1/net.ipv4.ip_forward=1/g' /etc/sysctl.conf
sudo sysctl -p

# Configure iptables for NAT
echo "🔀 Configuring NAT..."
sudo iptables -t nat -A POSTROUTING -o $INTERFACE -j MASQUERADE
sudo iptables -A FORWARD -i wlan0 -o $INTERFACE -j ACCEPT
sudo iptables -A FORWARD -i $INTERFACE -o wlan0 -m state --state RELATED,ESTABLISHED -j ACCEPT

# Save iptables rules
sudo iptables-save | sudo tee /etc/iptables.rules > /dev/null

# Create iptables restore script
sudo tee /etc/network/if-pre-up.d/iptablesload > /dev/null <<'EOF'
#!/bin/sh
iptables-restore < /etc/iptables.rules
exit 0
EOF

sudo chmod +x /etc/network/if-pre-up.d/iptablesload

# Enable and start services
echo "🚀 Starting services..."
sudo systemctl unmask hostapd
sudo systemctl enable hostapd
sudo systemctl enable dnsmasq
sudo systemctl restart hostapd
sudo systemctl restart dnsmasq

# Deploy OICS
echo "📦 Deploying OICS..."
cd "$(dirname "$0")/.."
./scripts/deploy.sh

# Create QR code for easy student access
echo "📱 Generating student access QR code..."
sudo apt-get install -y qrencode
QR_URL="http://$STATIC_IP"
QR_FILE="$DEPLOY_DIR/qr_access.png"
qrencode -s 10 -o "$QR_FILE" "$QR_URL"

echo ""
echo "🎉 Classroom Setup Complete!"
echo "==========================="
echo ""
echo "📊 System Information:"
echo "   Server IP:      $STATIC_IP"
echo "   Wi-Fi SSID:     $WIFI_SSID"
echo "   Wi-Fi Password: $WIFI_PASS"
echo "   Access URL:     http://$STATIC_IP"
echo ""
echo "📱 Student Instructions:"
echo "   1. Connect to Wi-Fi: $WIFI_SSID"
echo "   2. Open browser and go to: http://$STATIC_IP"
echo "   3. Or scan the QR code: $QR_FILE"
echo ""
echo "👨‍🏫 Teacher Instructions:"
echo "   1. Access admin panel: http://$STATIC_IP/admin"
echo "   2. Create classrooms and upload content"
echo "   3. Monitor student activity"
echo ""
echo "🔧 Troubleshooting:"
echo "   - Check services: systemctl status hostapd dnsmasq"
echo "   - View logs: journalctl -u hostapd -u dnsmasq"
echo "   - Restart OICS: cd $DEPLOY_DIR && docker-compose restart"
echo ""
echo "✅