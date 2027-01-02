# Virtual networks and load balancing

## In one breath

A virtual network is your own private address space inside a cloud, where you decide what can talk to what. A load balancer is the front door that spreads requests over several healthy copies of your service. Most connection problems come down to four questions: is there a name, a route, permission and something listening.

## The problem it solves

You deploy an API and a database. The API cannot reach the database. Someone opens the database to the whole internet, it starts working, and everyone moves on. Months later you find strangers trying passwords against it.

The opposite also happens. The rules are locked so tightly that nobody understands them. A new service times out, and three people spend a day changing settings at random.

The wrong idea under both is that networking is a set of boxes you click until the error goes away.

The real job is to decide which things must be reachable from outside, which only from inside, and which from nowhere except one caller. Then make traffic follow that design, and be able to explain any single connection hop by hop.

You meet this in every deployment, in every private database, in every call from your cluster to a model provider, and in the classic interview question about what happens between typing an address and seeing a page.

## Building the picture

Start with addresses. A network is given a private range, written in a notation called CIDR, which says how many leading bits are fixed. A shorter fixed part means more addresses. You choose the range once, and changing it later is painful.

Avoid ranges that overlap with other networks you may connect to, such as your office or another team. Two networks with the same addresses cannot be joined cleanly.

Now divide the network into subnets. A subnet is a slice of the range where you place resources. The useful division is by exposure. A public subnet has a route to and from the internet. A private subnet does not accept connections from the internet.

Put the load balancer in the public part. Put your application and database in private ones. Users can reach the front door and nothing behind it.

But the application still needs to call out, for instance to download a package or call a model provider. A private machine has no public address. So you add network address translation, shortened to NAT. It lets connections start from inside and brings the replies back, without letting strangers start connections inward.

Next, permission. A firewall rule says which source may reach which port. The important habit is to name the caller, not a wide address range. The database accepts the database port from the application's group, and from nothing else.

Finally, put several copies of the application behind the load balancer. It checks each one and sends requests only to those that answer well. Now a single copy can fail or be replaced without users noticing.

Here is where the simple picture breaks. One NAT device or one copy of anything in one availability zone means one zone failure stops everything. Spread the load balancer, the application and the outbound path across at least two zones.

## The mental model

Think of an office building.

The network is the building. Subnets are floors. The reception desk is the load balancer, the only place visitors go. Door badges are firewall rules. A mailroom that sends letters out and accepts only replies is the translation gateway.

A visitor reaches reception, reception picks a free colleague, and that colleague may enter the records room because of their badge, while the visitor never can.

The takeaway line is this. Expose one front door, let everything else be private, and grant access to callers rather than to places.

## The types, going deeper

### The names on each cloud

On Amazon the network is a VPC. Security groups are attached to resources and only contain rules that allow traffic. They are stateful, which means replies to an allowed connection are let through automatically. Network access control lists work at the subnet level, can also deny and are stateless, so you must allow both directions.

On Azure the network is a virtual network, often shortened to VNet. Filtering is done with network security groups, on subnets or network interfaces. A virtual network and its subnets span all availability zones in the region.

On Google Cloud a VPC network is global, and its subnets are regional. Firewall rules belong to the network and apply to the virtual machines. This differs from Amazon, where a VPC lives in one region and each subnet in one zone.

That difference is a good interview detail, because people carry the Amazon shape into other clouds.

### Routes

A route table says where packets for a range should go. Traffic within the network stays local. A route for everything else points at an internet gateway in a public subnet, or at the translation gateway in a private one.

When a connection fails, check the route in both directions. The request may arrive while the reply has no way back.

### Reaching cloud services privately

Your application calls object storage or a managed database. That traffic can go out through translation to a public address, or over a private path.

Private endpoints put the service behind a private address inside your network. Amazon calls this PrivateLink and also offers gateway endpoints for some services. Azure calls it Private Link, and Google offers Private Service Connect and private access options.

The benefits are that traffic avoids the public internet, you can close the public door on the service, and you may save translation charges. The cost is more to manage, and a common failure: the name still resolves to the public address because private name resolution was not set up.

### Joining networks

Peering connects two networks so they can talk privately. It is usually not transitive, meaning that if the first peers with the second, and the second with the third, the first cannot reach the third through it. Check your provider's rules.

With many networks, peering everything becomes unmanageable, and teams use a central hub, called a transit gateway or similar. To reach an office or data centre, use an encrypted tunnel called a VPN, or a dedicated physical link.

### Two levels of load balancing

A layer four balancer works with connections. It sees addresses and ports and forwards bytes. It is fast and handles any protocol.

A layer seven balancer understands HTTP. It can route by host name or path, end the encrypted connection, add headers, and retry or redirect.

On Amazon these are the Network Load Balancer and the Application Load Balancer. Azure has Load Balancer for layer four and Application Gateway for layer seven, with Front Door at the global edge. Google Cloud has a load balancing family covering both levels, including global options.

### Health checks

A health check is a small request the balancer makes to each copy. It should answer the question, can this copy serve traffic right now.

Be careful about checking dependencies. If every copy reports unhealthy because the database is briefly slow, the balancer removes all of them, and a partial problem becomes a complete outage. Check what is specific to this copy, and monitor shared dependencies separately.

### Timeouts, draining and long connections

Every hop has an idle timeout. The Amazon application balancer closes an idle connection after sixty seconds by default. A model response that pauses longer than that, or a quiet streaming connection, gets cut. Send periodic heartbeats, raise the timeout, or turn long work into an asynchronous job.

Keep the application's own keep alive timeout longer than the balancer's. Otherwise the application may close a connection just as the balancer reuses it, which shows up as occasional gateway errors.

When removing a copy, drain it first. The balancer stops sending new requests and lets the current ones finish. Your application must also handle the shutdown signal and wait for in flight work.

Long lived connections spread badly. A gRPC client that holds one connection sends everything to one copy behind a layer four balancer. Use a balancer that understands requests, or balance in the client.

### Encryption at the front door

The balancer often holds the certificate and decrypts the traffic. That is called TLS termination. It simplifies certificates. If your rules require encryption inside the network too, the balancer opens a second encrypted connection to the application.

When the balancer terminates the connection, your application sees the balancer's address. The real client address arrives in a forwarded header. Trust that header only from your own proxies, because anyone can write one.

### Debugging a connection

Work through four questions in order. Does the name resolve, and to the address you expect. Is there a route to that address and back. Do the rules allow that port from that source. Is something listening on the port.

The symptom helps. An immediate refusal usually means you reached a machine and nothing was listening. A long timeout usually means packets were silently dropped by a rule or a missing route. A certificate or authentication error means the network part already works.

### A walked request

A user's browser asks the name service for your address and gets the load balancer. It opens an encrypted connection there. The balancer picks a healthy copy in one of two zones and forwards the request.

The application connects to the database on a private address, allowed because the database's rule names the application's group. It calls a model provider, leaving through the translation gateway. The answer travels back along the same connections.

If you can tell that story for your own service, naming each rule on the way, you understand its network.

### Global entry

For users far apart, a global load balancer or a content delivery network takes the connection at a nearby location and carries it over the provider's network. This reduces setup delay, caches what can be cached and gives you one place for filtering attacks. It does not move your database closer, so a request that must read the data still travels.

### What it costs

Load balancers cost money for being there and for traffic through them. Translation gateways charge for the data they process. Moving data between zones, between regions and out to the internet is often charged too.

A chatty service split across zones, or a heavy download path through translation, can quietly become a large line on the bill. Look at data transfer when you look at cost.

## In the real world

Consider a retrieval service on a cluster. The public balancer sends requests to the ingress. The cluster nodes sit in private subnets across zones. The database and cache have private addresses and accept only the cluster. Object storage is reached through a private endpoint. Calls to model providers leave through one controlled outbound path, which can be logged and restricted, so a compromised component cannot send data anywhere it likes.

## Questions to sit with

### The connection to your database times out. Is it the password?

Think before listening on.

Answer: Very unlikely. A timeout means you did not get as far as being asked for a password. Check that the name resolves to the private address, that a route exists both ways and that the database's rules allow your source and port.

### What makes a subnet public?

Think before listening on.

Answer: Mainly its routing. On Amazon, a public subnet has a route to an internet gateway, and a resource also needs a public address to be reached directly. The name you give the subnet changes nothing. Other clouds express this differently, so check routes and addresses rather than labels.

### Your streaming responses are cut off at about sixty seconds of silence. Why?

Think before listening on.

Answer: An idle timeout on a balancer or proxy is closing the connection. Find which hop it is, then send heartbeats during quiet periods or raise the timeout. For very long work, return a job identifier and let the client poll or subscribe.

### All instances were marked unhealthy at once. What do you suspect?

Think before listening on.

Answer: A shared cause. Most likely the health check depends on a database or outside service that slowed down, or a rule change now blocks the checker itself. Separate the check for this copy from checks on shared dependencies.

### Why not just give the application servers public addresses and skip the translation gateway?

Think before listening on.

Answer: It works and may cost less, but each server becomes directly reachable, so one wrong rule exposes it. A private placement gives a second layer of protection and a single outbound path you can log. State the trade off rather than calling one always right.

## Practice

First, draw your own service's network from memory, with every hop from a user to the database. You pass if you can name the rule that allows each hop.

Second, in a test account, create a public and a private subnet and break one thing at a time: the route, the rule, then the listener. You pass if you can predict the error message before you try.

Third, run a server that sends nothing for two minutes behind a load balancer. You pass if you see the cut and then fix it with heartbeats.

## Related docs

The load balancing doc and the connection management doc in the system design folders cover algorithms and connection behaviour. The identity docs in the identity folder explain who a caller is, which network rules alone cannot tell you.

## Sources

- Amazon VPC, security groups: https://docs.aws.amazon.com/vpc/latest/userguide/vpc-security-groups.html
- Amazon, Application Load Balancers: https://docs.aws.amazon.com/elasticloadbalancing/latest/application/application-load-balancers.html
- Microsoft, Azure virtual network overview: https://learn.microsoft.com/azure/virtual-network/virtual-networks-overview
- Google Cloud, VPC networks: https://docs.cloud.google.com/vpc/docs/vpc
