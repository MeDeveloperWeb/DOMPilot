/* Acme Admin fixture data. Test accounts (fixture only):
 *   admin@acme.test / Admin@123      (Owner: everything)
 *   support@acme.test / Support@123  (Support)
 *   viewer@acme.test / Viewer@123    (read-only: edit/delete disabled)
 */
window.ACME_ACCOUNTS = [
  { email: 'admin@acme.test', password: 'Admin@123', name: 'Admin', role: 'Owner' },
  { email: 'support@acme.test', password: 'Support@123', name: 'Support Desk', role: 'Support' },
  { email: 'viewer@acme.test', password: 'Viewer@123', name: 'Read-only Viewer', role: 'Viewer' },
];

(function () {
  // [name, team, role, status]
  const rows = [
    ['Aarav Gupta', 'Engineering', 'Editor', 'Active'], ['Abhishek Yadav', 'Sales', 'Viewer', 'Active'],
    ['Aditi Rao', 'Marketing', 'Editor', 'Active'], ['Akash Patel', 'Engineering', 'Viewer', 'Suspended'],
    ['Ananya Das', 'Design', 'Editor', 'Active'], ['Anjali Mishra', 'Support', 'Support', 'Active'],
    ['Arjun Nair', 'Engineering', 'Editor', 'Active'], ['Ayesha Siddiqui', 'Finance', 'Viewer', 'Invited'],
    ['Bhavna Kulkarni', 'Marketing', 'Viewer', 'Active'], ['Chetan Bhatia', 'Sales', 'Editor', 'Suspended'],
    ['Deepak Joshi', 'Support', 'Support', 'Active'], ['Divya Menon', 'Design', 'Viewer', 'Active'],
    ['Farhan Ali', 'Engineering', 'Admin', 'Active'], ['Gaurav Chauhan', 'Sales', 'Viewer', 'Invited'],
    ['Harsh Vardhan', 'Engineering', 'Viewer', 'Suspended'], ['Ishita Banerjee', 'Marketing', 'Editor', 'Active'],
    ['Jatin Arora', 'Finance', 'Editor', 'Active'], ['Kabir Saxena', 'Design', 'Viewer', 'Invited'],
    ['Karan Malhotra', 'Sales', 'Editor', 'Active'], ['Karan Mehta', 'Sales', 'Viewer', 'Active'],
    ['Kavya Pillai', 'Engineering', 'Editor', 'Active'], ['Lakshmi Narayan', 'Finance', 'Viewer', 'Active'],
    ['Manish Tiwari', 'Support', 'Support', 'Suspended'], ['Meera Iyer', 'Finance', 'Admin', 'Active'],
    ['Mohit Agarwal', 'Sales', 'Editor', 'Active'], ['Nikita Kapoor', 'Marketing', 'Viewer', 'Active'],
    ['Nikhil Desai', 'Engineering', 'Viewer', 'Active'], ['Pooja Hegde', 'Design', 'Editor', 'Active'],
    ['Pranav Shetty', 'Engineering', 'Editor', 'Invited'], ['Priya Sharma', 'Marketing', 'Viewer', 'Active'],
    ['Rahul Verma', 'Sales', 'Editor', 'Active'], ['Ravi Teja', 'Support', 'Viewer', 'Active'],
    ['Riya Sen', 'Design', 'Viewer', 'Suspended'], ['Rohit Bansal', 'Finance', 'Editor', 'Active'],
    ['Sameer Khan', 'Engineering', 'Viewer', 'Suspended'], ['Sanjay Dubey', 'Sales', 'Viewer', 'Suspended'],
    ['Shreya Ghosh', 'Marketing', 'Editor', 'Active'], ['Siddharth Jain', 'Engineering', 'Admin', 'Active'],
    ['Sneha Rao', 'Support', 'Support', 'Active'], ['Sneha Reddy', 'Design', 'Editor', 'Active'],
    ['Suresh Rana', 'Sales', 'Viewer', 'Active'], ['Tanvi Shah', 'Finance', 'Viewer', 'Invited'],
    ['Varun Dhingra', 'Marketing', 'Viewer', 'Suspended'], ['Vikram Sethi', 'Finance', 'Editor', 'Active'],
    ['Vikram Singh', 'Engineering', 'Viewer', 'Active'], ['Yash Thakur', 'Sales', 'Editor', 'Invited'],
    ['Zoya Khan', 'Design', 'Viewer', 'Active'],
  ];
  const ago = ['12 minutes ago', '2 hours ago', '5 hours ago', 'Yesterday', '2 days ago', '4 days ago', 'Last week', '3 weeks ago'];
  const joined = ['Jan 2024', 'Mar 2024', 'Jun 2024', 'Aug 2024', 'Nov 2024', 'Feb 2025', 'May 2025', 'Sep 2025'];
  window.ACME_SEED_USERS = rows.map((r, i) => ({
    id: 'u-' + (101 + i), name: r[0], email: r[0].toLowerCase().replace(/\s+/g, '.') + '@acme.test',
    team: r[1], role: r[2], status: r[3],
    lastActive: r[3] === 'Invited' ? 'Never' : ago[(i * 5) % ago.length], joined: joined[(i * 3) % joined.length],
  }));

  const customers = ['Rohan Mehra', 'Sunita Rao', 'Imran Shaikh', 'Kiran Bedi', 'Alok Nath', 'Preeti Jain', 'Tarun Gill',
    'Megha Rawat', 'Nitin Goel', 'Farah Naaz', 'Ritu Arora', 'Gopal Krishnan', 'Simran Kaur', 'Ajay Rana', 'Pallavi Joshi'];
  const items = ['Wireless Earbuds', 'Running Shoes', 'Laptop Backpack', 'Electric Kettle', 'Smartwatch', 'Denim Jacket',
    'Table Lamp', 'Mixer Grinder', 'Bluetooth Speaker', 'Leather Wallet'];
  const amounts = [1299, 3695, 1899, 1199, 1799, 3499, 1349, 3999, 2999, 1999, 2598, 749, 4490, 899, 2499];
  const status = {
    1064: 'Pending', 1063: 'Pending', 1062: 'Shipped', 1061: 'Delivered', 1060: 'Shipped', 1059: 'Delivered',
    1058: 'Pending', 1057: 'Shipped', 1056: 'Delivered', 1055: 'Cancelled', 1054: 'Delivered', 1053: 'Shipped',
    1052: 'Delivered', 1051: 'Refunded', 1050: 'Delivered', 1049: 'Pending', 1048: 'Delivered', 1047: 'Shipped',
    1046: 'Delivered', 1045: 'Delivered', 1044: 'Refunded', 1043: 'Delivered', 1042: 'Delivered', 1041: 'Shipped',
    1040: 'Delivered', 1039: 'Cancelled', 1038: 'Delivered', 1037: 'Delivered', 1036: 'Delivered', 1035: 'Delivered',
  };
  const orders = [];
  for (let n = 1064, k = 0; n >= 1035; n--, k++) {
    const day = 28 - Math.floor(k * 0.9);
    orders.push({
      id: 'ORD-' + n, customer: customers[k % customers.length], item: items[(k * 3) % items.length],
      qty: 1 + (k % 3 === 2 ? 1 : 0), amount: amounts[k % amounts.length] * (1 + (k % 3 === 2 ? 1 : 0)),
      date: day + ' Nov 2026', status: status[n], refund: status[n] === 'Refunded' ? { amount: amounts[k % amounts.length], reason: 'Customer changed mind' } : null,
    });
  }
  window.ACME_SEED_ORDERS = orders;
  window.ACME_TEAMS = ['Engineering', 'Sales', 'Marketing', 'Support', 'Finance', 'Design'];
  window.ACME_ROLES = ['Admin', 'Editor', 'Viewer', 'Support'];
  window.ACME_REFUND_REASONS = ['Damaged item', 'Wrong item sent', 'Customer changed mind', 'Late delivery', 'Other'];
})();
